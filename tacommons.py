import pywikibot
import toolforge

site = pywikibot.Site('commons', 'commons')

# pages where the text is the same as when they were last marked
query = """
    SELECT page_id, page_latest
    FROM page
    JOIN (
        SELECT rt_page, MAX(rt_revision) AS marked
        FROM revtag
        WHERE rt_type = 'tp:mark'
        GROUP BY rt_page
    ) AS tags ON rt_page = page_id
    JOIN slots AS new_slot ON new_slot.slot_revision_id = page_latest AND new_slot.slot_role_id = 1
    JOIN content AS new ON new.content_id = new_slot.slot_content_id
    JOIN slots AS old_slot ON old_slot.slot_revision_id = marked AND old_slot.slot_role_id = 1
    JOIN content AS old ON old.content_id = old_slot.slot_content_id
    WHERE page_latest > marked AND new.content_sha1 = old.content_sha1
"""

with toolforge.connect('commonswiki') as db, db.cursor() as cursor:
    cursor.execute(query)
    pages = cursor.fetchall()

for page_id, revision in pages:
    try:
        site.simple_request(
            action='markfortranslation', pageid=page_id, revid=revision, token=site.tokens['csrf'],
        ).submit()
    except pywikibot.exceptions.APIError as error:
        print(page_id, error)
