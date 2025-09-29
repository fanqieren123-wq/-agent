from Bio import Entrez
import json
import re
import os
from datetime import datetime

Entrez.email = "fanqieren123@gmail.com"

def parse_medline_records(medline_text):
    """
    解析MEDLINE格式文本为结构化数据
    """
    # 按PMID分割记录
    records_raw = re.split(r'\n(?=PMID- )', medline_text.strip())
    
    parsed_records = []
    for record_text in records_raw:
        if record_text.strip():
            record = {}
            
            # 提取PMID
            pmid_match = re.search(r'PMID- (\d+)', record_text)
            record['PMID'] = pmid_match.group(1) if pmid_match else ''
            
            # 提取标题
            title_lines = []
            in_title = False
            for line in record_text.split('\n'):
                if line.startswith('TI  - '):
                    in_title = True
                    title_lines.append(line[6:].strip())
                elif in_title and line.startswith('      '):
                    title_lines.append(line[6:].strip())
                elif in_title and not line.startswith('      '):
                    break
            record['title'] = ' '.join(title_lines) if title_lines else ''
            
            # 提取期刊
            jt_match = re.search(r'JT  - (.+)', record_text)
            record['journal'] = jt_match.group(1).strip() if jt_match else ''
            
            # 提取发表日期
            dp_match = re.search(r'DP  - (.+)', record_text)
            record['date'] = dp_match.group(1).strip() if dp_match else ''
            
            # 提取摘要
            abstract_lines = []
            in_abstract = False
            for line in record_text.split('\n'):
                if line.startswith('AB  - '):
                    in_abstract = True
                    abstract_lines.append(line[6:].strip())
                elif in_abstract and line.startswith('      '):
                    abstract_lines.append(line[6:].strip())
                elif in_abstract and not line.startswith('      '):
                    break
            record['abstract'] = ' '.join(abstract_lines) if abstract_lines else ''
            
            # 提取第一作者机构
            ad_lines = []
            for line in record_text.split('\n'):
                if line.startswith('AD  - '):
                    ad_lines.append(line[6:].strip())
                elif ad_lines and line.startswith('      '):
                    ad_lines[-1] += ' ' + line[6:].strip()
                elif ad_lines and not line.startswith('      '):
                    break
            record['first_affiliation'] = ad_lines[0] if ad_lines else ''
            
            # 提取关键词
            keywords = re.findall(r'OT  - (.+)', record_text)
            record['keywords'] = keywords
            
            # 添加获取时间
            record['fetch_time'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            parsed_records.append(record)
    
    return parsed_records

def load_existing_data(filename="pubmed_results.json"):
    """
    加载现有的JSON数据文件
    """
    if os.path.exists(filename):
        try:
            with open(filename, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"读取现有文件时出错: {e}")
            return {}
    return {}

def merge_data(existing_data, new_search_term, new_ids, new_records):
    """
    合并现有数据和新数据
    """
    # 如果没有现有数据，创建新的结构
    if not existing_data:
        merged_data = {
            "search_terms": {},
            "all_records": {},
            "metadata": {
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
        }
    else:
        merged_data = existing_data
        merged_data["metadata"]["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # 确保必要字段存在
    if "search_terms" not in merged_data:
        merged_data["search_terms"] = {}
    if "all_records" not in merged_data:
        merged_data["all_records"] = {}
    
    # 更新搜索词记录
    if new_search_term not in merged_data["search_terms"]:
        merged_data["search_terms"][new_search_term] = {
            "ids": [],
            "first_searched": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "last_searched": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
    else:
        # 更新最后搜索时间
        merged_data["search_terms"][new_search_term]["last_searched"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # 记录新增的ID数量
    existing_ids_set = set(merged_data["search_terms"][new_search_term]["ids"])
    new_ids_set = set(new_ids)
    
    # 更新该搜索词的ID列表（去重）
    added_count = 0
    for new_id in new_ids:
        if new_id not in existing_ids_set:
            merged_data["search_terms"][new_search_term]["ids"].append(new_id)
            added_count += 1
    
    # 添加新记录到总记录中（去重）
    for record in new_records:
        pmid = record.get('PMID')
        if pmid and pmid not in merged_data["all_records"]:
            merged_data["all_records"][pmid] = record
    
    return merged_data, added_count

def search_and_save_pubmed(search_term, retmax=5, filename="pubmed_results.json"):
    """
    搜索PubMed并保存结果（支持增量更新，确保获取足够的新文献）
    """
    print(f"正在搜索: {search_term}")
    
    # 加载现有数据
    existing_data = load_existing_data(filename)
    
    # 获取已存在的ID列表
    existing_ids = set()
    if search_term in existing_data.get("search_terms", {}):
        existing_ids = set(existing_data["search_terms"][search_term]["ids"])
    
    # 初始化变量
    new_ids = []
    total_searched = 0
    batch_size = min(retmax * 2, 100)  # 每批搜索的数量，最大100
    max_attempts = 10  # 最大尝试次数，防止无限循环
    attempts = 0
    
    # 持续搜索直到获取足够数量的新文献或达到最大尝试次数
    while len(new_ids) < retmax and attempts < max_attempts:
        # PubMed搜索支持retstart参数用于分页
        handle = Entrez.esearch(
            db="pubmed", 
            term=search_term, 
            retmax=batch_size,
            retstart=total_searched
        )
        search_result = Entrez.read(handle)
        ids = search_result["IdList"]
        
        # 如果没有更多结果，退出循环
        if not ids:
            print("没有更多文献可以获取")
            break
        
        # 过滤掉已存在的ID
        batch_new_ids = [id for id in ids if id not in existing_ids]
        
        # 添加新ID到结果列表中
        new_ids.extend(batch_new_ids)
        
        # 更新已搜索的文献总数
        total_searched += len(ids)
        attempts += 1
        
        print(f"第{attempts}次搜索: 找到{len(batch_new_ids)}篇新文献，累计{len(new_ids)}篇")
        
        # 如果本次搜索没有新文献，说明可能已经遍历完所有文献
        if len(batch_new_ids) == 0 and len(ids) > 0:
            # 检查是否已经搜索了大量文献但没有新结果
            if attempts > 3 and len(new_ids) == 0:
                print("已搜索较多文献但未找到新文献，停止搜索")
                break
    
    # 限制新文献数量不超过所需数量
    new_ids = new_ids[:retmax]
    
    if not new_ids:
        print("没有找到新文献")
        return
    
    print(f"总共获取到 {len(new_ids)} 篇新文献")
    
    # 获取详细信息（使用medline格式）
    handle = Entrez.efetch(db="pubmed", id=",".join(new_ids), rettype="medline", retmode="text")
    results = handle.read()
    
    # 解析每篇文献的信息
    parsed_records = parse_medline_records(results)
    
    # 合并数据
    merged_data, added_count = merge_data(existing_data, search_term, new_ids, parsed_records)
    
    # 保存为JSON格式
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(merged_data, f, indent=2, ensure_ascii=False)
    
    # 显示结果统计
    if search_term in existing_data.get("search_terms", {}):
        old_count = len(existing_data["search_terms"][search_term]["ids"])
        new_count = len(merged_data["search_terms"][search_term]["ids"])
        print(f"结果已保存到 {filename} 文件中")
        print(f"本次新增 {added_count} 篇文献，该搜索词累计 {new_count} 篇文献")
    else:
        print(f"结果已保存到 {filename} 文件中")
        print(f"本次新增 {len(parsed_records)} 篇文献")
    
    return merged_data
def show_statistics(filename="pubmed_results.json"):
    """
    显示数据统计信息
    """
    data = load_existing_data(filename)
    if not data or "search_terms" not in data:
        print("暂无数据")
        return
    
    print("\n=== 数据统计 ===")
    print(f"创建时间: {data['metadata'].get('created_at', 'N/A')}")
    print(f"最后更新: {data['metadata'].get('last_updated', 'N/A')}")
    print(f"总文献数: {len(data['all_records'])}")
    print(f"搜索词数量: {len(data['search_terms'])}")
    
    print("\n搜索词详情:")
    for term, info in data['search_terms'].items():
        print(f"  - {term}: {len(info['ids'])} 篇文献")
        print(f"    首次搜索: {info.get('first_searched', 'N/A')}")
        print(f"    最后搜索: {info.get('last_searched', 'N/A')}")

# 主程序 - 支持交互式搜索
def main():
    filename = "pubmed_results.json"
    
    while True:
        search_term = input("\n请输入搜索词 (输入 'quit' 退出, 'stats' 查看统计): ").strip()
        
        if search_term.lower() == 'quit':
            break
        elif search_term.lower() == 'stats':
            show_statistics(filename)
            continue
        elif not search_term:
            print("搜索词不能为空")
            continue
        
        try:
            retmax = input("请输入最大返回结果数 (默认5): ").strip()
            retmax = int(retmax) if retmax.isdigit() else 5
        except ValueError:
            retmax = 5
        
        search_and_save_pubmed(search_term, retmax, filename)
        show_statistics(filename)

# 或者使用预定义的搜索词列表
def batch_search():
    search_terms = [
        "myocardial infarction",
        "cardiovascular disease", 
        "stroke",
        "heart failure"
    ]
    
    filename = "pubmed_results.json"
    
    for term in search_terms:
        search_and_save_pubmed(term, retmax=20, filename=filename)
    
    show_statistics(filename)

if __name__ == "__main__":
    # 选择运行模式
    mode = input("选择运行模式:\n1. 交互式搜索\n2. 批量搜索\n请输入选择 (1 或 2): ").strip()
    
    if mode == "1":
        main()
    elif mode == "2":
        batch_search()
    else:
        print("无效选择，运行交互式搜索模式")
        main()