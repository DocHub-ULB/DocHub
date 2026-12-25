# Changelog

This page tries to contain all use facing changes made on DocHub.

# Unreleased

 * Show moderators the date of each pending moderator request on the moderator management page

# 2026.12.0

 * Let you share a document anonymously: check a box on the upload form and nobody can see who shared it. You can't edit or delete it afterwards, only moderators can
 * Let existing users sign in with a code sent by email, alongside the ULB login
 * Keep the footer at the bottom of the logged-out pages without a useless scrollbar, and split it on two lines so it no longer wraps in the middle of words
 * Load the home page photo sooner, so the page shows up faster on phones
 * Add an icon for when you add DocHub to the home screen of an iPhone or iPad

# 2026.11.0

 * Add a bulk upload page to share a whole folder: pick a folder with one subfolder per course, check where each file goes, then send them all. You can set tags in the file names with a "#", for example "#exa #cor Examen juin.pdf"
 * Add a short page that tells you which data DocHub keeps and how to ask us to see, correct or delete it, with a link in the footer
 * Stop sending your name, your email and your IP address to our bug tracker

# 2026.10.1

 * Upgrade dependencies to fix security issues in image and PDF processing (Pillow, pypdf) and in certificates (certifi)

# 2026.10.0

 * Use gender-neutral wording across the moderation pages, the course page, the home page and the welcome page ("modérateur·trice", "étudiant·es", ...)
 * Tell you right away when you upload a document that is already on DocHub, with a link to it, instead of rejecting it silently in the background
 * Redesign the upload page: a large drop zone that shows the name and size of the file you picked
 * Show upload errors in a clear notice box instead of small text that was easy to miss
 * Redesign the document edit page

# 2026.9.3

 * Count only logged-in visits in the stats: the catalogue browser and the course search counted logged-out visitors and crawlers, which inflated their numbers
 * Point to the archives from the top of the catalogue: a hand-written note links down to the archives at the bottom of the list, where the word "archives" is circled
 * Link to the catalogue archives and the stats from the footer, instead of "Partager un doc" and "Contribuer au code"

# 2026.9.2

 * Replace the up and down votes on documents with a single like: give a heart to a document that helped you
 * Say what is wrong with a document through the report form, which asks for a reason, instead of a silent downvote
 * Show the number of likes next to the views and the downloads in the course list
 * Make the report dialog shorter and friendlier: clearer reasons, and no wording that blames the person who shared the document
 * Use a more readable font for document titles in the course page list
 * Tell you where to look when a course is missing from the catalogue: the last column now ends with a link to the archives

# 2026.9.1

 * Browse the catalogue of past academic years: each edition is kept as an archive you can explore. This makes it easier to import the 2026-27 catalog.
 * Fix program names in the catalogue: options ("finalités") showed their parent program's name, so several programs looked identical
 * Partner schools (École Royale Militaire, Bruface, AgroParisTech, ...) are now listed on their own instead of as ULB faculties
 * Hide programs that have no course at all, instead of letting you click into an empty page
 * Group the "masters en enseignement" under their own heading, and group elective courses of a bloc under "Cours au choix"
 * Redesign the archive banner and the link to the archives in the catalogue
 * Rework the logged-out course and document pages: they now say what is behind the login, show a preview of the page waiting for you, and count the documents, views and followers
 * Reassure visitors before they log in: the connection goes through auth.ulb.be, DocHub never sees your password, and the site is free and ad-free

# 2026.9.0

 * Big redesign: new logo, top bar, footer, home page, course pages, moderation pages, and the catalogue browser
 * Add a dedicated welcome page for logged-out visitors
 * Add a page picker in the document viewer so you can jump straight to any page
 * Add a course picker so you can start sharing a document without digging through the catalogue first
 * Rename "uploader/déposer" to "partager" across the site, for consistency
 * Various smaller fixes and polish along the way (empty states, search dropdown, moderation banners, and more)

# 2026.8.0

 * Fix PDF preview that failed to load

# 2026.6.0

 * Auto-recover from common CAS login errors (stale bookmark, refreshed callback) instead of showing an error page

# 2026.5.4

 * Show the deployed version in the footer, linked to the changelog

# 2026.5.3

*No user facing changes*

# 2026.5.2

 * Add a /stats/ page with charts of DocHub activity over time
 * Track more activity on /stats/ (views, downloads, searches, follows, pages traffic, feature usage, ...)
 * Add document moderation history view showing all actions taken on a document
 * Fix login errors when ULB changes your email or netid
 * Log CAS authentication failures in the admin for easier debugging

# 2026.5.1

Moderation:
 * show document counts in the moderation tree
 * show document counts and registration date in pending moderator requests
 * warn moderators when a candidate account is very recent (<1 month) or has few uploads (<5)

# 2026.5.0

Moderation:
 * moderators can now edit any document
 * moderators can now approve new moderators
 * admins can now add and remove moderators
 * add a moderation tree view showing who promoted whom
 * add a public moderation transparency log

Fixes:
 * fix bulk upload Turbo error
 * fix catalog navigation flicker

# 2026.4.0 

 * Add a institutional disclaimer and contribution call on the login page

# 2026.3.0

 * Fix a few performace issues
 * Fix PDF download error for documents without PDF files
 * Improve search results layout and archived courses visibility

# 2025.12.1

 * Add a "report this document" feature

# 2025.12.0

 * Upgrade to Django 6.0
 * Switch to jsdelivr for the CDN
 * Migrate from unoconv (deprecated) to unoserver

# 2025.6.0

 * Switch to UV as the package manager
 * Upgrade dependencies
 * Switch to Python 3.13
 * Remove deprecated `filemagic` and replace with `python-magic`
 * Remove unmaintained docker compose setup

# 2024.3.0 

 * Upgrade JS libraries (notable change is Turbo 8)
 * Add view transitions (fancy animations when changing pages)
 * Allow uploading documents on archived courses (but with a warning)
 * Usual python packages update

# 2023.9.0 - Codename NEWTREE

We are now using the new tree !

 * The old tree is still available, in an "archives" root category
 * Categories and courses now have an "is_archive" flag
 * A link to the archives is available in the finder
 * Courses in the archive with no documents were deleted as they have no value and clutter the search
 * When a course is empty, we suggest looking in the archives
 * The finder now shows icons for faculties, to separate masters from bachelors, ...

Bonuses:

 * Improve `better_name()` so the tree is nicer
 * In the document list, make it clear that imported documents are imported
 * Packages update

# 2023.7.0

 * Show real thumbnails for the documents
 * In catalog, order documents by creation date, not edition

# 2023.6.0

 * Show hidden document to the authors/admin and allow modification of this state
 * Add course slug to the display of "Documents récents"
 * Fix makefile to load correctly the tree & the courses

# 2023.5.0

 * Add CHANGELOG.md and CONTRIBUTING.md
 * Remove unused dependency on `markdown`
 * Package upgrade
 * Add a "staff pick" label on Documents replacing the old confusion between certified and "officiel" tags
 * Switch to psycopg3
 * Add a notice that it is not a ULB website and that students should use the UV
 * Add a notice reminding users that copyright law is still applicable

# 2023.2.0

 * Remove conditional import of "magic" as the compatibility issue disappeared
 * Update dependencies
