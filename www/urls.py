from django.conf import settings
from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path
from django.views.generic import TemplateView

import users.views
import www.views
from catalog.sitemap import CourseSitemap
from documents.sitemap import DocumentSitemap

sitemaps = {
    "course": CourseSitemap,
    "document": DocumentSitemap,
}

urlpatterns = [
    path("", www.views.index, name="index"),
    path("search/", include("search.urls")),
    path("catalog/", include(("catalog.urls", "catalog"), namespace="catalog")),
    path("documents/", include("documents.urls")),
    path("users/", include("users.urls")),
    path("moderation/", include("moderation.urls")),
    path("stats/", include("stats.urls")),
    path("admin/", admin.site.urls),
    path("syslogin", LoginView.as_view(template_name="syslogin.html"), name="syslogin"),
    path("login", users.views.login_view, name="login"),
    path("login/cas", users.views.cas_login_view, name="cas_login"),
    path("auth-ulb", users.views.auth_ulb, name="auth-ulb"),
    path("login/email/", users.views.email_login_view, name="email_login"),
    path(
        "login/email/code/", users.views.email_login_code_view, name="email_login_code"
    ),
    path(
        "login/email/link/<str:token>/",
        users.views.email_login_link_view,
        name="email_login_link",
    ),
    path(
        "login/email/name/", users.views.email_login_name_view, name="email_login_name"
    ),
    path("logout", LogoutView.as_view(next_page="/"), name="logout"),
    path("rgpd", TemplateView.as_view(template_name="rgpd.html"), name="rgpd"),
    path(
        "sitemap.xml",
        sitemap,
        {"sitemaps": sitemaps},
        name="django.contrib.sitemaps.views.sitemap",
    ),
]

handler400 = "www.error.error400"
handler403 = "www.error.error403"
handler404 = "www.error.error404"
handler500 = "www.error.error500"

if settings.DEBUG:
    from django.conf.urls.static import static

    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += [
        path("favicon.ico", www.views.favicon),
    ]

    if "debug_toolbar" in settings.INSTALLED_APPS:
        import debug_toolbar

        urlpatterns.extend(
            [
                path("__debug__/", include(debug_toolbar.urls)),
            ]
        )
