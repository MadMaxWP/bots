import re

import pywikibot
import toolforge
from pywikibot import pagegenerators

site = pywikibot.Site('en', 'wikipedia')

# files tagged as orphan that are used somewhere
query = """
    SELECT page_title
    FROM linktarget AS category
    JOIN categorylinks ON cl_target_id = category.lt_id
    JOIN page ON page_id = cl_from
    JOIN linktarget AS file ON file.lt_namespace = 6 AND file.lt_title = page_title
    WHERE category.lt_namespace = 14 AND category.lt_title = 'Wikipedia_orphaned_files'
    AND page_namespace = 6 AND page_is_redirect = 0
    AND EXISTS (SELECT 1 FROM imagelinks WHERE il_target_id = file.lt_id)
    ORDER BY page_id
"""

with toolforge.connect('enwiki') as db, db.cursor() as cursor:
    cursor.execute(query)
    files = [pywikibot.FilePage(site, row[0].decode()) for row in cursor.fetchall()]

for page in pagegenerators.PreloadingGenerator(files):
    text = re.sub(r'\{\{\s*[Oo]rphan\s*image\s*\}\}\s*', '', page.text)
    if text != page.text:
        page.text = text
        try:
            page.save(
                'File contains inbound links ([[Wikipedia:Bots/Requests for approval/DreamRimmer bot 3|bot]])',
                minor=False, bot=True,
            )
        except pywikibot.exceptions.PageSaveRelatedError as error:
            print(error)
