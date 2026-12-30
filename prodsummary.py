import re
from datetime import datetime, timezone

import mwparserfromhell
import pywikibot
from pywikibot import pagegenerators

site = pywikibot.Site('en', 'wikipedia')
category = pywikibot.Category(site, 'Category:All articles proposed for deletion')
pages = list(pagegenerators.PreloadingGenerator(category.articles(), groupsize=50, quiet=True))

descriptions = {}
for start in range(0, len(pages), 50):
    result = site.simple_request(
        action='query', prop='description', formatversion=2,
        titles=[page.title() for page in pages[start:start + 50]],
    ).submit()
    for item in result['query']['pages']:
        descriptions[item['title']] = item.get('description')

names = {}
for page in pages:
    title = page.title()
    description = descriptions.get(title)
    # no short description here, try wikidata
    if not description:
        try:
            description = pywikibot.ItemPage.fromPage(page).get()['descriptions'].get('en')
        except pywikibot.exceptions.Error:
            description = None
    description = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', description or '')).strip()
    names[title] = f'[[:{title}]] <small>({description})</small>' if description else f'[[:{title}]]'

articles, failed, multiple = [], [], []
for page in pages:
    title = page.title()
    templates = [
        template for template in mwparserfromhell.parse(page.text).filter_templates()
        if template.name.strip().lower() in ('proposed deletion/dated', 'prod blp/dated', 'prod llm/dated')
    ]
    if not templates:
        failed.append((title, ''))
        continue
    if len(templates) > 1:
        multiple.append(title)

    template = templates[0]
    kind = template.name.strip().lower()
    concern, timestamp, nominator = [
        template.get(name).value.strip() if template.has(name) else ''
        for name in ('concern', 'timestamp', 'nom')
    ]
    concern = re.sub(r'\[\[(?!:)', '[[:', concern).replace('\n', '<br>')
    days = ''
    if kind == 'prod blp/dated':
        concern += ' (<small>BLP prod</small>)'
    elif kind == 'prod llm/dated':
        concern += ' (<small>LLM prod</small>)'
        days = '|5'
    elif nominator:
        concern += f' (<small>proposed by [[User:{nominator}|{nominator}]]</small>)'

    try:
        tagged = datetime.strptime(timestamp, '%Y%m%d%H%M%S')
    except ValueError:
        failed.append((title, f'{{{{tl|{template.name.strip()}}}}}'))
        continue
    articles.append((
        tagged, title, concern, f'{{{{PROD expiry|{tagged:%Y-%m-%d %H:%M}{days}}}}}',
    ))

articles.sort(key=lambda article: article[0])

table = '{| border=1 cellpadding=6 cellspacing=0 cellalign=top\n|+\n'
text = (
    'This is a list of articles tagged according to the [[:WP:PROD]] policy as of '
    f"''{datetime.now(timezone.utc):%H:%M, %d %B %Y (UTC)}''\n\n==Summary==\n\n"
    f"{table}| '''Time of nomination''' || '''Article''' || '''Reason''' || '''Expiry'''\n"
)
for tagged, title, concern, expiry in articles:
    text += f'|-\n| {tagged:%d&nbsp;%B&nbsp;%H:%M} || {names[title]} || {concern} || {expiry}\n'
text += '|}\n\n'

if failed:
    text += f"== Failed to parse ==\n\n{table}| '''Article''' || '''Prod tag'''\n"
    for title, tag in failed:
        text += f'|-\n| {names[title]} || {tag}\n'
    text += '|}\n\n'

if multiple:
    text += '== Articles with multiple prod tags ==\n'
    for title in multiple:
        text += f'* {names[title]}\n'
    text += '\n'

text += (
    f'<!--\nCount of articles\nArticles in table:    {len(articles)}\nArticles in category: {len(pages)}\n'
    'These two numbers should be the same unless some articles are tagged multiple times\n-->\n'
)

report = pywikibot.Page(site, 'User:DreamRimmer bot II/ProdSummary')
report.text = text
report.save('Updating PROD list (bot)')
