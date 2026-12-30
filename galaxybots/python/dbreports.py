import re
import sys
from datetime import datetime, timezone

import pymysql
import pywikibot
import toolforge

site = pywikibot.Site('en', 'wikipedia')

in_category = """
    EXISTS (
        SELECT 1 FROM categorylinks JOIN linktarget ON lt_id = cl_target_id
        WHERE cl_from = page_id AND lt_namespace = 14 AND lt_title = '{}'
    )
"""
orphaned = """
    SELECT img_name
    FROM linktarget
    JOIN categorylinks ON cl_target_id = lt_id
    JOIN page ON page_id = cl_from
    JOIN image ON img_name = page_title
    WHERE lt_namespace = 14 AND lt_title = 'Wikipedia_orphaned_files'
"""

reports = [
    ('Smallest orphaned free files by bytes', '[[:File:{}]]', f"""
        {orphaned}
        ORDER BY img_size
        LIMIT 200
    """),
    ('Largest orphaned free files by bytes', '[[:File:{}]]', f"""
        {orphaned}
        ORDER BY img_size DESC
        LIMIT 200
    """),
    ('Files credited to Getty Images', '[[:File:{}]]', """
        SELECT img_name
        FROM image
        WHERE img_media_type = 'BITMAP' AND img_metadata REGEXP '(?i).*?(getty).*?'
        LIMIT 500
    """),
    ('Files credited to The Associated Press', '[[:File:{}]]', """
        SELECT img_name
        FROM image
        WHERE img_media_type = 'BITMAP' AND img_metadata REGEXP '(?i).*?(AP Photo).*?'
        LIMIT 500
    """),
    ('Unusually large IP talk pages', '[[User talk:{}]]', """
        SELECT page_title
        FROM page
        WHERE page_namespace = 3 AND page_len > 262144
        AND page_title REGEXP '(^([0-9]{1,3}[.]){3}[0-9]{1,3}$|^([[:alnum:]]{1,4}[:]){7})'
        LIMIT 500
    """),
    ('Unusually large user talk pages', '[[User talk:{}]]', """
        SELECT page_title
        FROM page
        WHERE page_namespace = 3 AND page_len > 1048576 AND page_title NOT LIKE '%/%'
        LIMIT 500
    """),
    ('Smallest orphaned free files by resolution', '[[:File:{}]]', f"""
        {orphaned}
        AND img_media_type = 'BITMAP' AND img_width < 550 AND img_height < 550
        LIMIT 500
    """),
    ('Fully protected user talk pages', '[[User talk:{}]]', """
        SELECT page_title
        FROM page
        JOIN page_restrictions ON pr_page = page_id
        WHERE pr_level = 'sysop' AND pr_type = 'edit'
        AND page_namespace = 3 AND page_is_redirect = 0 AND page_title NOT LIKE '%/%'
        LIMIT 500
    """),
    ('Timed Text without a corresponding File', '{{{{No redirect|TimedText:{}}}}}', """
        SELECT subtitles.page_title
        FROM page subtitles
        LEFT JOIN page file ON file.page_namespace = 6 AND file.page_title = REGEXP_SUBSTR(
            subtitles.page_title, '(?i).+.(mid|ogg|ogv|oga|flac|opus|wav|webm|mp3|midi|mpg|mpeg)'
        )
        WHERE subtitles.page_namespace = 710 AND file.page_title IS NULL
        LIMIT 500
    """),
    ('Confirmed autoconfirmed users', '[[Special:UserRights/{}]]', """
        SELECT user_name
        FROM user
        JOIN user_groups ON ug_user = user_id
        WHERE ug_group = 'confirmed' AND ug_expiry IS NULL AND user_editcount > 9
        AND user_registration < DATE_FORMAT(NOW() - INTERVAL 4 DAY, '%Y%m%d%H%i%S')
        LIMIT 500
    """),
    ('Orphaned low-resolution free files', '[[:File:{}]]', f"""
        {orphaned}
        AND img_media_type = 'BITMAP' AND img_width < 425 AND img_height < 425
        AND NOT {in_category.format('All_files_proposed_for_deletion')}
        LIMIT 1500
    """),
    ('Free files without a machine-readable source', '[[:File:{}]]', f"""
        SELECT img_name
        FROM linktarget
        JOIN categorylinks ON cl_target_id = lt_id
        JOIN page ON page_id = cl_from
        JOIN image ON img_name = page_title
        WHERE lt_namespace = 14 AND lt_title = 'Files_with_no_machine-readable_source'
        AND NOT {in_category.format('All_non-free_media')}
        AND NOT {in_category.format('Wikipedia_files_tagged_as_own_work')}
        AND NOT {in_category.format('Self-published_work')}
        AND NOT {in_category.format('User-created_public_domain_files')}
        AND NOT EXISTS (
            SELECT 1 FROM templatelinks JOIN linktarget ON lt_id = tl_target_id
            WHERE tl_from = page_id AND lt_title IN ('Information', 'Keep_local')
        )
        LIMIT 1000
    """),
    ('Non-free PDFs', '[[:File:{}]]', f"""
        SELECT page_title
        FROM page
        WHERE page_namespace = 6 AND page_title LIKE '%.pdf'
        AND {in_category.format('All_non-free_media')}
        LIMIT 500
    """),
    ('Free files which link to Flickr', '[[:File:{}]]', f"""
        SELECT DISTINCT page_title
        FROM page
        JOIN externallinks ON el_from = page_id
        WHERE page_namespace = 6 AND el_to_domain_index LIKE '%flickr%'
        AND {in_category.format('All_free_media')}
        LIMIT 500
    """),
    ('Filenames with multiple extensions', '[[:File:{}]]', """
        SELECT img_name
        FROM image
        WHERE img_name REGEXP CONCAT(
            '(?i).*?([.](djvu|flac|gif|jpeg|jpg|mid|midi|mp3|mpeg|mpg|oga|ogg|',
            'ogv|opus|pdf|png|svg|tif|tiff|wav|webm|webp|xcf|bmp)){2,}'
        )
        LIMIT 500
    """),
]

failed = []
for name, link, query in reports:
    page = pywikibot.Page(site, f'Wikipedia:Database reports/{name}')
    # {{database report}} updates this one, not us
    if re.search(r'{{\s*database report', page.text, re.IGNORECASE):
        continue
    try:
        with toolforge.connect('enwiki', cluster='analytics') as db, db.cursor() as cursor:
            cursor.execute(query)
            titles = [row[0].decode().replace('_', ' ') for row in cursor.fetchall()]
        page.text = (
            f'This report updated at <onlyinclude>{datetime.now(timezone.utc):%H:%M, %d %B %Y (UTC)}</onlyinclude> '
            '{{Bots|deny=luckyrename}} \n' + ''.join(f'*{link.format(title)}\n' for title in titles)
        )
        page.save(
            'Update database reports ([[Wikipedia:Bots/Requests for approval/GalaxyBot|bot]])',
            minor=False, bot=True,
        )
    except (pymysql.MySQLError, pywikibot.exceptions.Error) as error:
        failed.append(f'{name}: {error}')

# one bad report does not stop the others, but the job still fails and mails
if failed:
    sys.exit('\n'.join(failed))
