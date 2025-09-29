# pmc_agent.py
from Bio import Entrez
from dashscope import Generation
import dashscope
import json
import xml.etree.ElementTree as ET
from html import unescape
from pathlib import Path
import re, csv
import io

# 配置
Entrez.email = "youremail@example.com"
dashscope.base_http_api_url = 'https://dashscope.aliyuncs.com/api/v1'
QWEN_API_KEY = "sk-033e8ab2d4ac43e1ada0a61de08c0d1e"

# XML转TXT相关函数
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

def convert_xml_to_txt(xml_data, output_dir="pmc_txt", keywords=""):
    """将XML数据转换为TXT文件"""
    try:
        # 创建输出目录
        out_dir = Path(output_dir)
        out_dir.mkdir(exist_ok=True)
        
        # 解析XML数据
        root = ET.fromstring(xml_data)

        if root.tag.endswith("pmc-articleset"):
            articles = root.findall("./article")            # 只取直属子节点，避免误匹配
        elif root.tag.endswith("article"):
            articles = [root]
        else:
            # 兜底：遍历所有 article
            articles = list(root.iter("article"))

        # 逐篇写出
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

        return {
            "status": "success",
            "count": len(articles),
            "output_dir": str(out_dir.resolve()),
            "message": f"成功转换{len(articles)}篇文献到{output_dir}目录"
        }
    except Exception as e:
        return {
            "status": "error",
            "message": f"转换失败: {str(e)}"
        }

# 工具函数：下载PMC文献并直接转换为TXT
def download_pmc_articles(keywords, max_results=10):
    """下载PMC文章并直接转换为TXT格式"""
    try:
        # 构建搜索词
        search_term = f"open access[filter] AND ({keywords})"
        print(f"正在搜索: {search_term}")
        
        # 搜索
        search = Entrez.esearch(db="pmc", term=search_term, retmax=max_results)
        ids = Entrez.read(search)["IdList"]
        
        if not ids:
            return {"status": "error", "message": "未找到相关文献"}
        
        print(f"找到 {len(ids)} 篇文章，PMCID: {ids}")
        
        # 下载
        handle = Entrez.efetch(db="pmc", id=",".join(ids), retmode="xml")
        xml_data = handle.read()
        
        # 直接转换为TXT，不保存XML文件
        folder_name = f"pmc_{keywords.replace(' ', '_')}"
        convert_result = convert_xml_to_txt(xml_data, folder_name, keywords)
        
        return {
            "status": "success", 
            "count": len(ids), 
            "pmcids": ids, 
            "output_dir": folder_name,
            "convert_result": convert_result,
            "message": f"成功下载并转换{len(ids)}篇文献到{folder_name}目录"
        }
    except Exception as e:
        return {"status": "error", "message": f"下载失败: {str(e)}"}

# Agent工具定义
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "download_pmc_articles",
            "description": "根据关键词搜索并下载PMC开放获取文献，直接转换为TXT格式",
            "parameters": {
                "type": "object",
                "properties": {
                    "keywords": {
                        "type": "string",
                        "description": "搜索文献的关键词，例如: machine learning, cancer research"
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "最大返回结果数，默认为10",
                        "default": 10
                    }
                },
                "required": ["keywords"]
            }
        }
    }
]

def pmc_research_agent():
    """PMC文献研究Agent"""
    print("=== PMC文献智能研究助手 ===")
    print("您好！我是您的文献研究助手，可以帮您搜索PMC上的学术文献并直接转换为TXT格式。")
    print("请告诉我您需要什么主题的文献，我会自动为您查找并转换。")
    print("输入 'quit' 或 'exit' 退出程序。\n")
    
    while True:
        # 获取用户输入
        user_input = input("您需要什么主题的文献？ ").strip()
        
        if user_input.lower() in ['quit', 'exit', '退出']:
            print("再见！")
            break
            
        if not user_input:
            print("请输入有效的研究主题。")
            continue
        
        # 调用Qwen分析用户需求
        messages = [
            {
                "role": "system", 
                "content": """你是一个专业的学术研究助手。用户会告诉你他们需要的文献主题，
                你需要分析用户的需求，提取关键词，并调用download_pmc_articles工具来下载相关文献。
                注意:max_results参数通常是5-10之间的小数值。"""
            },
            {
                "role": "user", 
                "content": user_input
            }
        ]
        
        # 调用Qwen，允许工具调用
        response = Generation.call(
            api_key=QWEN_API_KEY,
            model="qwen2-72b-instruct",
            messages=messages,
            result_format="message",
            tools=TOOLS
        )
        
        if response.status_code != 200:
            print(f"调用Qwen失败: {response.message}")
            continue
            
        message = response.output.choices[0].message
        
        # 检查是否需要调用工具
        if 'tool_calls' in message:
            # 执行工具调用
            tool_call = message['tool_calls'][0]
            function_name = tool_call['function']['name']
            arguments = json.loads(tool_call['function']['arguments'])
            
            print(f"正在为您下载并转换关于'{arguments['keywords']}'的文献...")
            
            if function_name == "download_pmc_articles":
                result = download_pmc_articles(**arguments)
                print(result["message"])
                
                # 向用户汇报结果
                if result["status"] == "success":
                    follow_up = f"已成功下载并转换{result['count']}篇关于'{arguments['keywords']}'的文献到{result['output_dir']}目录。还有什么我可以帮您的吗？"
                else:
                    follow_up = f"下载失败：{result['message']}。请尝试其他关键词。"
                    
                # 向用户汇报结果
                report_messages = [
                    {"role": "system", "content": "你是一个学术研究助手，刚才已经根据用户需求下载并转换了文献，请汇报结果。"},
                    {"role": "user", "content": follow_up}
                ]
                
                report_response = Generation.call(
                    api_key=QWEN_API_KEY,
                    model="qwen2-72b-instruct",
                    messages=report_messages,
                    result_format="message"
                )
                
                if report_response.status_code == 200:
                    print(report_response.output.choices[0].message.content)
            else:
                print("不支持的工具调用")
        else:
            # 直接回复用户
            print(message['content'])

if __name__ == "__main__":
    pmc_research_agent()