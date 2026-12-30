"""
helpers/feed_xml.py — Aufbau von Feed und Zoo-Liste.

Gemeinsam für den Server (routes/feed.py) und die statische Ablage
(tools/publish_static.py). Die Basisadresse gibt der Aufrufer vor.
"""

from datetime import timezone
from email.utils import formatdate

FEED_NS      = "https://zooguide.app/rss/1.0"
FEED_VERSION = "1.0"

# Spalten in der Reihenfolge, die build_feed erwartet.
ZOO_COLUMNS = """id, slug, name, url, description,
                 top_left_latitude, top_left_longitude,
                 data_version, media_version, icon_url"""


def _xml_escape(value) -> str:
    if not value:
        return ""
    return (str(value)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;"))


def _rfc2822(dt) -> str:
    """datetime → RFC 2822 für RSS pubDate / lastBuildDate."""
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return formatdate(dt.timestamp(), usegmt=True)


def build_feed(zoo_row, item_rows, base_url: str) -> str:
    """
    zoo_row  — eine Zeile mit ZOO_COLUMNS
    item_rows — Liste von (version, file_size, exported_at, changelog)
    """
    (zoo_id, slug, name, zoo_url, description,
     latitude, longitude, data_version, media_version, icon_url) = zoo_row

    feed_url   = f"{base_url}/feed/{slug}"
    sqlite_url = f"{base_url}/db/{slug}"

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0"',
        f'     xmlns:zoo="{FEED_NS}"',
        '     xmlns:atom="http://www.w3.org/2005/Atom">',
        '  <channel>',
        f'    <title>{_xml_escape(name)}</title>',
        f'    <link>{_xml_escape(zoo_url or feed_url)}</link>',
        f'    <atom:link href="{_xml_escape(feed_url)}" rel="self" type="application/rss+xml"/>',
        f'    <description>{_xml_escape(description or name)} — ZooGuide Datenfeed</description>',
        '    <language>de</language>',
        '    <generator>ZooGuide Server</generator>',
        '',
        '    <!-- Zoo-Metadaten -->',
        f'    <zoo:feedVersion>{FEED_VERSION}</zoo:feedVersion>',
        f'    <zoo:slug>{_xml_escape(slug)}</zoo:slug>',
        f'    <zoo:version>{data_version}</zoo:version>',
        f'    <zoo:mediaVersion>{media_version}</zoo:mediaVersion>',
        f'    <zoo:displayName>{_xml_escape(name)}</zoo:displayName>',
        f'    <zoo:id>{zoo_id}</zoo:id>',
    ]

    if latitude is not None:
        lines.append(f'    <zoo:latitude>{latitude}</zoo:latitude>')
    if longitude is not None:
        lines.append(f'    <zoo:longitude>{longitude}</zoo:longitude>')
    if zoo_url:
        lines.append(f'    <zoo:website>{_xml_escape(zoo_url)}</zoo:website>')
    if icon_url:
        lines += [
            '',
            '    <!-- Zoo Icon (RSS 2.0 standard <image> element) -->',
            '    <image>',
            f'      <url>{_xml_escape(icon_url)}</url>',
            f'      <title>{_xml_escape(name)}</title>',
            f'      <link>{_xml_escape(zoo_url or feed_url)}</link>',
            '    </image>',
            f'    <zoo:iconUrl>{_xml_escape(icon_url)}</zoo:iconUrl>',
        ]

    for (version, file_size, exported_at, changelog) in item_rows:
        lines += [
            '',
            '    <item>',
            f'      <title>{_xml_escape(name)} v{version}</title>',
            f'      <guid isPermaLink="false">{_xml_escape(slug)}-{version}</guid>',
            f'      <pubDate>{_rfc2822(exported_at)}</pubDate>',
        ]
        if changelog:
            lines.append(f'      <description>{_xml_escape(changelog)}</description>')
        lines += [
            f'      <zoo:version>{version}</zoo:version>',
            f'      <enclosure url="{_xml_escape(sqlite_url)}"',
            f'                 length="{file_size or 0}"',
            '                 type="application/x-sqlite3+gzip"/>',
            f'      <zoo:mediaBundle url="{_xml_escape(base_url)}/media-bundle/{_xml_escape(slug)}"'
            f'                       mediaVersion="{media_version}"'
            '                       type="application/zip"/>',
            '    </item>',
        ]

    lines += ['  </channel>', '</rss>']
    return "\n".join(lines)


def zoo_list(zoos, base_url: str) -> list:
    """zoos — Liste von (slug, name, data_version)."""
    return [
        {
            "slug":     slug,
            "name":     name,
            "version":  version,
            "feed_url": f"{base_url}/feed/{slug}",
        }
        for slug, name, version in zoos
    ]
