from Bio import Entrez
import json
import re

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
            
            parsed_records.append(record)
    
    return parsed_records

# 检索
handle = Entrez.esearch(db="pubmed", term="myocardial infarction", retmax=5)
ids = Entrez.read(handle)["IdList"]

if ids:
    # 获取详细信息（使用medline格式）
    handle = Entrez.efetch(db="pubmed", id=",".join(ids), rettype="medline", retmode="text")
    results = handle.read()
    
    # 保存为文本文件
    with open("pubmed_results.txt", "w", encoding="utf-8") as f:
        f.write(results)
    
    # 解析每篇文献的信息
    parsed_records = parse_medline_records(results)
    
    # 保存为JSON格式
    data = {
        "search_term": "myocardial infarction",
        "ids": ids,
        "records": parsed_records,
        "results": results
    }
    
    with open("pubmed_results.json", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    
    print("结果已保存到 pubmed_results.txt 和 pubmed_results.json 文件中")
    
    # 显示解析结果
    print("\n解析的文献信息:")
    for i, record in enumerate(parsed_records):
        print(f"\n文献 {i+1}:")
        print(f"PMID: {record.get('PMID', 'N/A')}")
        print(f"标题: {record.get('title', 'N/A')[:80]}...")
        print(f"期刊: {record.get('journal', 'N/A')}")
        print(f"发表日期: {record.get('date', 'N/A')}")
        print(f"机构: {record.get('first_affiliation', 'N/A')[:60]}...")