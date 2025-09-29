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
import concurrent.futures
import time
from datetime import datetime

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
        "filename": f"{base}.txt"  # 修改这里：不添加序号前缀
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
            # 修改这里：不添加序号前缀，保持文件名一致性
            filename = meta['filename']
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
            "message": f"成功转换{len(articles)}篇文献到{output_dir}目录",
            "articles": index_rows
        }
    except Exception as e:
        return {
            "status": "error",
            "message": f"转换失败: {str(e)}"
        }

# LLM分析相关函数
def extract_relevant_content(content, max_length=3000):
    """提取论文中的关键内容段落"""
    lines = content.split('\n')
    relevant_lines = []
    
    # 扩展关键词列表，包含更多与数据相关的关键字
    key_indicators = [
        "abstract", "introduction", "method", "data", "patient", "sample", "study", "trial",
        "目的", "方法", "数据", "患者", "样本", "研究", "试验", "队列", "数据库", "results", "result",
        "participants", "cohort", "population", "inclusion", "exclusion", "criteria",
        "outcome", "endpoint", "design", "retrospective", "prospective", "random",
        "table 1", "baseline", "characteristics", "收集", "纳入", "排除", "基线",
        "primary", "secondary", "aim", "objective", "purpose", "novelty", "strength",
        "pico", "population", "intervention", "comparator", "数据来源", "数据收集"
    ]
    
    for i, line in enumerate(lines):
        line_lower = line.lower().strip()
        
        # 更宽松的筛选条件，捕获更多相关内容
        if (len(line.strip()) > 20 and len(line.strip()) < 800) or \
           any(indicator in line_lower for indicator in key_indicators) or \
           (line_lower.startswith(('1.', '2.', '3.')) and len(line.strip()) > 20) or \
           ('n=' in line_lower and len(line.strip()) > 30):  # 捕获包含样本量的信息
            
            relevant_lines.append(line)
            
            # 包含前后文，增加上下文窗口
            for j in range(max(0, i-3), min(len(lines), i+4)):
                if j != i and lines[j] not in relevant_lines and len(lines[j].strip()) > 20:
                    relevant_lines.append(lines[j])
            
            relevant_lines = list(dict.fromkeys(relevant_lines))
    
    selected_content = '\n'.join(relevant_lines)
    if len(selected_content) > max_length:
        return selected_content[:max_length] + "\n...[内容截断]..."
    
    return selected_content

def extract_paper_idea_and_datasets(txt_file_path):
    """使用Qwen提取论文的核心想法和多个数据集信息"""
    try:
        with open(txt_file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        relevant_content = extract_relevant_content(content, 3000)
        
        prompt = f"""
请仔细分析以下医学论文内容，提取核心研究想法和所有相关的数据集/患者群体信息：

论文内容：
{relevant_content}

请按以下JSON格式回答：
{{
    "core_idea": {{
        "one_sentence": "用一句话概括论文的核心研究想法",
        "research_question": "研究问题/目标",
        "innovation": "创新点/贡献",
        "pico": {{
            "population": "研究人群（P）",
            "intervention": "干预措施（I）",
            "comparator": "对照/比较（C）",
            "outcome": "主要结局指标（O）"
        }}
    }},
    "research_design": "研究设计（如：前瞻性队列研究、回顾性研究、RCT、Meta分析等）",
    "primary_outcomes": ["主要结局指标1", "主要结局指标2"],
    "datasets": [
        {{
            "name": "数据集/患者群体名称",
            "description": "数据/患者/样本的详细描述",
            "data_type": "数据类型（如：患者数据、影像数据、基因数据、临床试验数据、动物实验数据等）",
            "size": "数据规模（如：患者数量、样本量等，例如：n=150, 200例患者）",
            "source": "数据来源（如：某医院、多中心、公共数据库如TCGA、UK Biobank等）",
            "time_range": "数据收集时间范围（如：2018年1月-2022年12月）",
            "inclusion_criteria": "纳入标准",
            "exclusion_criteria": "排除标准",
            "key_characteristics": {{
                "age": "年龄特征（如：中位数55岁）",
                "gender": "性别比例",
                "disease_stage": "疾病分期",
                "other": "其他关键特征"
            }},
            "data_features": "数据特点/预处理方式",
            "availability": "数据可用性说明",
            "primary_endpoint": "主要终点/标注方式"
        }}
    ],
    "medical_area": "医学领域（如：肿瘤学、心血管病学、神经病学等）"
}}

医学文献特别注意：
1. 仔细查找论文中提到的所有患者群体、临床数据或实验组
2. 医学论文常用术语：患者队列、临床数据、病例资料、试验组、对照组、前瞻性、回顾性等
3. 注意识别样本量信息（通常以"n=数字"形式出现）
4. 如果有多个研究群体（如不同治疗组、不同医院的数据等），请分别列出
5. 回答必须是有效的JSON格式
6. 如果某些信息未提及，可以留空或写"N/A"
7. PICO要素如果论文中没有明确提及，可以写"N/A"
"""
        
        messages = [
            {
                "role": "system",
                "content": "你是一个专业的医学文献分析助手，擅长提取论文的核心研究想法和所有相关的数据集信息。请注意一篇论文可能涉及多个数据集或患者群体。请严格按照指定的JSON格式返回结果，不要添加任何额外的文本或解释。"
            },
            {
                "role": "user",
                "content": prompt
            }
        ]
        
        response = Generation.call(
            api_key=QWEN_API_KEY,
            model="qwen-plus",  # 使用更快的模型
            messages=messages,
            result_format="message",
            timeout=45  # 增加超时时间以处理更复杂的分析
        )
        
        if response.status_code == 200:
            result_text = response.output.choices[0].message.content
            
            try:
                import re
                json_match = re.search(r'\{.*\}', result_text, re.DOTALL)
                if json_match:
                    result_json = json.loads(json_match.group())
                    return {
                        "status": "success",
                        "file": str(txt_file_path),
                        "analysis": result_json
                    }
            except json.JSONDecodeError:
                return {
                    "status": "success",
                    "file": str(txt_file_path),
                    "analysis": {"raw_response": result_text}
                }
        else:
            return {
                "status": "error",
                "file": str(txt_file_path),
                "message": f"调用失败: {response.message}"
            }
            
    except Exception as e:
        return {
            "status": "error",
            "file": str(txt_file_path),
            "message": f"处理失败: {str(e)}"
        }
        

def batch_analyze_converted_papers(output_dir, articles_info, max_workers=5):
    """优化的批量分析函数 - 支持并行处理"""
    analysis_results = []
    
    print(f"\n=== 开始分析 {len(articles_info)} 篇文献 ===")
    
    # 增加并发数以提高速度
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        # 提交所有任务
        future_to_article = {}
        for i, article in enumerate(articles_info, 1):
            txt_file_path = Path(output_dir) / article['filename']
            if txt_file_path.exists():
                print(f"[{i}/{len(articles_info)}] 提交分析任务: {article['filename']}")
                future = executor.submit(analyze_single_paper, txt_file_path, article, i, len(articles_info))
                future_to_article[future] = article
            else:
                # 处理文件不存在的情况
                error_result = {
                    "status": "error",
                    "file": str(txt_file_path),
                    "message": "文件不存在",
                    "metadata": {
                        'pmcid': article.get('pmcid', 'N/A'),
                        'title': article.get('title', 'N/A'),
                        'journal': article.get('journal', 'N/A'),
                        'pub_date': article.get('pub_date', 'N/A')
                    }
                }
                analysis_results.append(error_result)
        
        # 收集结果
        completed = 0
        for future in concurrent.futures.as_completed(future_to_article):
            completed += 1
            try:
                result = future.result(timeout=60)  # 设置超时
                analysis_results.append(result)
                print(f"[进度] 已完成 {completed}/{len(future_to_article)} 篇文献分析")
            except Exception as e:
                article = future_to_article[future]
                error_result = {
                    "status": "error",
                    "file": str(Path(output_dir) / article['filename']),
                    "message": f"处理异常: {str(e)}",
                    "metadata": {
                        'pmcid': article.get('pmcid', 'N/A'),
                        'title': article.get('title', 'N/A'),
                        'journal': article.get('journal', 'N/A'),
                        'pub_date': article.get('pub_date', 'N/A')
                    }
                }
                analysis_results.append(error_result)
                print(f"[错误] 处理 {article['filename']} 时发生异常: {str(e)}")
    
    print(f"\n=== 批量分析完成 ===")
    success_count = len([r for r in analysis_results if r['status'] == 'success'])
    print(f"成功分析: {success_count}/{len(analysis_results)} 篇文献")
    
    return analysis_results

def analyze_single_paper(txt_file_path, article, current_index, total_count):
    """分析单篇论文"""
    start_time = time.time()
    print(f"[{current_index}/{total_count}] 开始分析: {article['filename']}")
    
    try:
        result = extract_paper_idea_and_datasets(txt_file_path)
        
        # 添加元数据信息
        if result['status'] == 'success':
            result['metadata'] = {
                'pmcid': article['pmcid'],
                'title': article['title'],
                'journal': article['journal'],
                'pub_date': article['pub_date']
            }
        
        end_time = time.time()
        duration = end_time - start_time
        print(f"[{current_index}/{total_count}] 完成分析: {article['filename']} (耗时: {duration:.1f}秒)")
        
        return result
        
    except Exception as e:
        end_time = time.time()
        duration = end_time - start_time
        print(f"[{current_index}/{total_count}] 分析失败: {article['filename']} (耗时: {duration:.1f}秒)")
        
        return {
            "status": "error",
            "file": str(txt_file_path),
            "message": f"处理失败: {str(e)}",
            "metadata": {
                'pmcid': article['pmcid'],
                'title': article['title'],
                'journal': article['journal'],
                'pub_date': article['pub_date']
            }
        }

def download_pmc_articles(keywords, max_results=10):
    """下载PMC文章并直接转换为TXT格式，然后自动分析内容"""
    try:
        start_time = time.time()
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 开始处理请求: {keywords}")
        
        # 构建搜索词（PMC支持类似PubMed的搜索语法）
        # 添加开放获取和人类研究过滤器以提高相关性
        search_term = f"({keywords}) AND open access[filter] AND humans[MeSH Terms]"
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 正在搜索: {search_term}")
        
        # 搜索
        search = Entrez.esearch(db="pmc", term=search_term, retmax=max_results)
        ids = Entrez.read(search)["IdList"]
        
        if not ids:
            # 如果没有结果，尝试放宽条件
            print(f"[{datetime.now().strftime('%H:%M:%S')}] 未找到结果，尝试放宽搜索条件...")
            search_term = f"({keywords}) AND open access[filter]"
            search = Entrez.esearch(db="pmc", term=search_term, retmax=max_results)
            ids = Entrez.read(search)["IdList"]
            
            if not ids:
                return {"status": "error", "message": "未找到相关文献"}
        
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 找到 {len(ids)} 篇文章，PMCID: {ids}")
        
        # 下载
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 开始下载文献...")
        handle = Entrez.efetch(db="pmc", id=",".join(ids), retmode="xml")
        xml_data = handle.read()
        
        # 直接转换为TXT，不保存XML文件
        # 清理文件夹名称，移除特殊字符
        clean_keywords = re.sub(r'[<>:"/\\|?*\[\]]', '_', keywords)  # 移除Windows不支持的字符
        clean_keywords = re.sub(r'_+', '_', clean_keywords)  # 将多个下划线替换为单个下划线
        clean_keywords = clean_keywords.strip('_')  # 移除首尾下划线
        folder_name = f"pmc_{clean_keywords}"
        
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 开始转换XML为TXT...")
        convert_result = convert_xml_to_txt(xml_data, folder_name, keywords)
        
        if convert_result["status"] == "success":
            # 自动分析转换后的论文
            print(f"[{datetime.now().strftime('%H:%M:%S')}] 正在自动分析转换后的论文...")
            articles_info = convert_result.get("articles", [])
            
            # 使用优化的批量分析函数
            analysis_results = batch_analyze_converted_papers(folder_name, articles_info, max_workers=5)
            
            # 保存分析结果到JSON文件
            analysis_file = Path(folder_name) / "analysis_results.json"
            with open(analysis_file, 'w', encoding='utf-8') as f:
                json.dump(analysis_results, f, ensure_ascii=False, indent=2)
            
            end_time = time.time()
            total_duration = end_time - start_time
            
            return {
                "status": "success", 
                "count": len(ids), 
                "pmcids": ids, 
                "output_dir": folder_name,
                "convert_result": convert_result,
                "analysis_results": analysis_results,
                "analysis_file": str(analysis_file),
                "message": f"成功下载并转换{len(ids)}篇文献到{folder_name}目录，并完成自动分析",
                "processing_time": f"{total_duration:.1f}秒"
            }
        else:
            return {
                "status": "error",
                "message": f"转换失败: {convert_result.get('message', '未知错误')}"
            }
    except Exception as e:
        return {"status": "error", "message": f"下载失败: {str(e)}"}

# Agent工具定义
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "download_pmc_articles",
            "description": "根据关键词搜索并下载PMC开放获取文献，直接转换为TXT格式并自动分析内容",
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
    print("请告诉我您需要什么主题的文献，我会自动为您查找、转换并分析。")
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
                "content": """你是一个专业的医学文献助手，专门为医生和医学研究人员服务。
                用户会用自然语言描述他们需要的医学文献，你需要准确理解他们的需求并提取合适的搜索关键词。

                理解用户需求时请考虑：
                1. 医学专业术语：疾病名称、治疗方法、药物名称、检查项目等
                2. 临床场景：诊断、治疗、预后、病例分析等
                3. 研究类型：临床试验、回顾性研究、前瞻性研究、Meta分析等
                4. 特殊需求：最新研究、指南解读、循证医学证据等

                PubMed搜索语法支持的字段标签：
                1. 文章信息类：
                   - [Title] 或 [TI]：文章标题，如 cancer[Title]
                   - [Abstract] 或 [AB]：摘要，如 immunotherapy[Abstract]
                   - [Title/Abstract] 或 [TIAB]：标题+摘要，如 AI[Title/Abstract]
                   - [All Fields]：全部字段，如 gene[All Fields]
                   - [Journal] 或 [TA]：期刊名称，如 Nature[Journal]
                   - [Volume] / [Issue]：卷期号，如 12[Volume]

                2. 作者与机构：
                   - [Author] 或 [AU]：作者姓名，如 Smith JA[Author]
                   - [First Author]：第一作者，如 Li Wei[First Author]
                   - [Last Author]：通讯作者，如 Zhang[Last Author]
                   - [Affiliation]：作者单位，如 Stanford[Affiliation]

                3. 主题词与分类：
                   - [MeSH Terms] 或 [MH]：医学主题词，如 Diabetes Mellitus[MeSH Terms]
                   - [Publication Type]：文章类型，如 review[Publication Type]
                   - [Substance Name]：化学/药物名称，如 Aspirin[Substance Name]
                   - [Grant Number]：资助编号，如 CA123456[Grant Number]

                4. 时间相关：
                   - [PDAT]：发表日期，如 2023[PDAT] 或 "2020/01/01"[PDAT] : "2023/12/31"[PDAT]
                   - [CRDT]：创建日期，如 2023[CRDT]
                   - [EDAT]：录入日期，如 2023[EDAT]

                关键词提取原则：
                - 保留医学术语的准确性
                - 中英文术语可以同时包含
                - 去除口语化表达但保留核心意思
                - max_results参数控制在5-15篇之间
                - 如果用户提到期刊名，使用[Journal]标签
                - 如果用户提到特定时间范围，使用[PDAT]标签

                医生常用表达示例：
                - "糖尿病最新的治疗方案" → 关键词："diabetes[MeSH Terms] AND treatment[Title/Abstract]"
                - "肺癌免疫治疗的疗效" → 关键词："lung cancer[Title/Abstract] AND immunotherapy[MeSH Terms]"
                - "高血压患者的心血管风险" → 关键词："hypertension[MeSH Terms] AND cardiovascular[Title/Abstract]"
                - "阿尔茨海默病的早期诊断" → 关键词："Alzheimer's disease[MeSH Terms] AND early diagnosis[Title/Abstract]"
                - "nature期刊上的癌症研究" → 关键词："cancer[MeSH Terms] AND Nature[Journal]"
                - "2023年的新冠疫苗研究" → 关键词："COVID-19 vaccine[Title/Abstract] AND 2023[PDAT]"

                输出格式要求：
                请严格按照以下JSON格式返回：
                {
                  "keywords": "提取的搜索关键词（使用PubMed语法）",
                  "max_results": 10,
                  "explanation": "关键词构建的解释"
                }

                示例：
                用户输入："癌症的10篇nature文章"
                输出：{
                  "keywords": "cancer[MeSH Terms] AND Nature[Journal]", 
                  "max_results": 10, 
                  "explanation": "提取'癌症'作为核心研究主题，使用MeSH术语提高准确性；'nature'识别为期刊名，使用[Journal]标签"
                }"""
            },
            {
                "role": "user", 
                "content": f"请分析以下用户请求并提取关键词：{user_input}"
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
            
            print(f"正在为您下载、转换并分析关于'{arguments['keywords']}'的文献...")
            
            if function_name == "download_pmc_articles":
                result = download_pmc_articles(**arguments)
                print(result["message"])
                
                # 向用户汇报结果
                if result["status"] == "success":
                    follow_up = f"已成功下载并转换{result['count']}篇关于'{arguments['keywords']}'的文献到{result['output_dir']}目录，并完成自动分析。分析结果保存在{result['analysis_file']}。还有什么我可以帮您的吗？"
                else:
                    follow_up = f"处理失败：{result['message']}。请尝试其他关键词。"
                    
                # 向用户汇报结果
                report_messages = [
                    {"role": "system", "content": "你是一个学术研究助手，刚才已经根据用户需求下载、转换并分析了文献，请汇报结果。"},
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