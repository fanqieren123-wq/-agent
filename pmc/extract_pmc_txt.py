import xml.etree.ElementTree as ET
from html import unescape
from pathlib import Path
import re, csv

# === 配置 ===
input_file = "pmc_oa.xml"        # 你 efetch 保存下来的 XML（可能包含多篇）
out_dir = Path("pmc_txt")        # 输出目录
out_dir.mkdir(exist_ok=True)

def get_text(elem):
    """递归抽取节点及其子节点的纯文本（含 tail）。"""
    if elem is None:
        return ""
    parts = []
    if elem.text:
        parts.append(elem.text)
    for child in elem:
        parts.append(get_text(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)

def slugify(s, default="article"):
    s = (s or "").strip()
    if not s:
        s = default
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s)
    return s[:80]

def parse_article(article):
    """从单篇 <article> 抽取元数据、摘要与正文，返回(基名, 文本, 元数据字典)。"""
    # 元数据
    title_el   = article.find(".//title-group/article-title")
    journal_el = article.find(".//journal-title-group/journal-title")
    doi_el     = article.find(".//article-id[@pub-id-type='doi']")
    pmcid_el   = article.find(".//article-id[@pub-id-type='pmcid']")
    pubdate_el = article.find(".//pub-date[@pub-type='epub']")

    title   = get_text(title_el).strip()
    journal = get_text(journal_el).strip()
    doi     = (doi_el.text or "").strip() if doi_el is not None else ""
    pmcid   = (pmcid_el.text or "").strip() if pmcid_el is not None else ""

    y = pubdate_el.findtext("year",  default="") if pubdate_el is not None else ""
    m = pubdate_el.findtext("month", default="") if pubdate_el is not None else ""
    d = pubdate_el.findtext("day",   default="") if pubdate_el is not None else ""
    pub_date = "-".join([p for p in [y, m.zfill(2) if m else "", d.zfill(2) if d else ""] if p])

    # 摘要
    abstracts = [get_text(p).strip()
                 for p in article.findall(".//abstract/p") if get_text(p).strip()]

    # 正文
    body = article.find(".//body")
    sections = []
    def iter_sections(parent):
        for sec in parent.findall("./sec"):
            title_elem = sec.find("./title")
            sec_title = get_text(title_elem).strip() if title_elem is not None else ""
            paras = [get_text(p).strip()
                    for p in sec.findall(".//p") if get_text(p).strip()]
            if paras or sec_title:
                sections.append((sec_title, paras))
            iter_sections(sec)

    if body is not None:
        top_paras = [get_text(p).strip() for p in body.findall("./p") if get_text(p).strip()]
        if top_paras:
            sections.append(("", top_paras))
        iter_sections(body)

    # 拼接纯文本
    lines = []
    header = f"{title}\n{journal} | DOI: {doi} | {pmcid} | Published: {pub_date}".strip()
    lines.append(header); lines.append("")
    if abstracts:
        lines.append("Abstract")
        lines.extend(abstracts)
        lines.append("")
    for sec_title, paras in sections:
        if sec_title:
            lines.append(sec_title)
        for para in paras:
            lines.append(unescape(para))
        lines.append("")
    plain_text = "\n".join(lines).strip()

    # 文件名优先用 PMCID，其次 DOI，最后标题
    base = slugify(pmcid or doi or title, default="article")
    meta = {
        "pmcid": pmcid, "doi": doi, "title": title, "journal": journal, "pub_date": pub_date,
        "filename": f"{base}.txt"
    }
    return base, plain_text, meta

# === 解析根节点，拿到所有 <article> ===
tree = ET.parse(input_file)
root = tree.getroot()

if root.tag.endswith("pmc-articleset"):
    articles = root.findall("./article")            # 只取直属子节点，避免误匹配
elif root.tag.endswith("article"):
    articles = [root]
else:
    # 兜底：遍历所有 article
    articles = list(root.iter("article"))

# === 逐篇写出 ===
index_rows = []
for i, art in enumerate(articles, 1):
    base, txt, meta = parse_article(art)
    # 避免重名
    filename = f"{i:03d}_{meta['filename']}"
    (out_dir / filename).write_text(txt, encoding="utf-8")
    meta["out_path"] = str(out_dir / filename)
    index_rows.append(meta)

# 索引表
with open(out_dir / "index.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["pmcid","doi","title","journal","pub_date","filename","out_path"])
    w.writeheader()
    w.writerows(index_rows)

print(f"解析完成：共 {len(articles)} 篇；输出目录：{out_dir.resolve()}")
