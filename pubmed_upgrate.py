from Bio import Entrez
import json

Entrez.email = "fanqieren123@gmail.com"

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
    
    # 同时保存为JSON格式（包含元数据）
    data = {
        "search_term": "myocardial infarction",
        "ids": ids,
        "results": results
    }
    
    with open("pubmed_results.json", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    
    print("结果已保存到 pubmed_results.txt 和 pubmed_results.json 文件中")