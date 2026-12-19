import logging
import xml.etree.ElementTree as ET

import requests
from django.conf import settings
from django.urls import reverse
from furl import furl

from users.email_login import find_user_by_email
from users.models import CasFailure, User

logger = logging.getLogger(__name__)


class UlbCasBackend:
    CAS_ENDPOINT = "https://auth.ulb.be/"
    XML_NAMESPACES = {
        "cas": "http://www.yale.edu/tp/cas",
    }

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None

    def authenticate(self, request, ticket=None):
        if not ticket:
            return None

        # Craft request to the CAS provider
        cas_ticket_url = furl(self.CAS_ENDPOINT)
        cas_ticket_url.path = "/proxyValidate"
        cas_ticket_url.args["ticket"] = ticket
        cas_ticket_url.args["service"] = self.get_service_url()

        # Send the request
        resp = requests.get(cas_ticket_url.url)

        if not resp.ok:
            raise CasRequestError(resp)

        user_dict = self._parse_response(resp.text)

        # Get or create a user from the parsed user_dict
        # Prefer matching by netid (primary CAS identifier), fall back to email.
        # The email fallback also finds the users that the email login created
        # (users/email_login.py), with the same address: the netid below then
        # replaces their placeholder netid.
        try:
            user = User.objects.get(netid=user_dict["netid"])
        except User.DoesNotExist:
            found = find_user_by_email(user_dict["email"])
            if found is not None:
                user = found
            else:
                user = User.objects.create_user(
                    netid=user_dict["netid"],
                    email=user_dict["email"],
                    first_name=user_dict["first_name"],
                    last_name=user_dict["last_name"],
                )

        # Sync all fields from CAS on every login
        user.netid = user_dict["netid"]
        user.first_name = user_dict["first_name"]
        user.last_name = user_dict["last_name"]

        # Only update email if no other user already has it
        conflict = (
            User.objects.filter(email=user_dict["email"]).exclude(pk=user.pk).first()
        )
        if conflict:
            CasFailure.objects.create(
                code="EMAIL_CONFLICT",
                details=(
                    f"CAS returned email {user_dict['email']} for user {user.netid} (id={user.pk}), "
                    f"but it belongs to user {conflict.netid} (id={conflict.pk})"
                ),
            )
        else:
            user.email = user_dict["email"]

        user.save()

        return user

    def _parse_response(self, xml):
        # Try to parse the response from the CAS provider
        try:
            tree = ET.fromstring(xml)
        except ET.ParseError as e:
            raise CasParseError("INVALID_XML", xml) from e

        success = tree.find(
            "./cas:authenticationSuccess", namespaces=self.XML_NAMESPACES
        )
        if success is None:
            failure = tree.find(
                "./cas:authenticationFailure", namespaces=self.XML_NAMESPACES
            )
            if failure is not None:
                # Distinct subclasses for the common codes
                code = failure.attrib.get("code")
                if code == "INVALID_TICKET":
                    raise CasInvalidTicket(code, failure.text)
                elif code == "INVALID_SERVICE":
                    raise CasInvalidService(code, failure.text)
                else:
                    raise CasRejectError(code, failure.text)
            else:
                raise CasParseError("UNKNOWN_STRUCTURE", xml)

        netid_node = success.find("cas:user", namespaces=self.XML_NAMESPACES)
        if netid_node is not None:
            netid = netid_node.text
        else:
            raise CasParseError("UNKNOWN_STRUCTURE", xml)

        email_node = success.find(
            "./cas:attributes/cas:mail", namespaces=self.XML_NAMESPACES
        )
        if email_node is not None:
            email = email_node.text
        else:
            email = f"{netid}@ulb.ac.be"

        first_name_node = success.find(
            "./cas:attributes/cas:givenName", namespaces=self.XML_NAMESPACES
        )
        last_name_node = success.find(
            "./cas:attributes/cas:sn", namespaces=self.XML_NAMESPACES
        )

        return {
            "netid": netid,
            "email": email,
            "first_name": (
                first_name_node.text if first_name_node is not None else netid
            ),
            "last_name": last_name_node.text if last_name_node is not None else netid,
        }

    @classmethod
    def get_login_url(cls):
        url = furl(cls.CAS_ENDPOINT)
        url.path = "/login"
        url.args["service"] = cls.get_service_url()

        return url.url

    @classmethod
    def get_service_url(cls):
        url = furl(settings.BASE_URL)
        url.path = reverse("auth-ulb")
        return url.url


class CasError(Exception):
    pass


class CasRequestError(CasError):
    pass


class CasParseError(CasError):
    def __init__(self, code, debug):
        super().__init__(code, debug)
        self.code = code
        self.debug = debug


class CasRejectError(CasError):
    def __init__(self, code, debug):
        super().__init__(code, debug)
        self.code = code
        self.debug = debug


class CasInvalidTicket(CasRejectError):
    pass


class CasInvalidService(CasRejectError):
    pass
