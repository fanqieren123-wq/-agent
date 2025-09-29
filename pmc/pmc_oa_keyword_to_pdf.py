from Bio import Entrez

# 设置邮箱
Entrez.email = "youremail@example.com"

# 自定义搜索关键词
keywords = "medical agent"
search_term = f"open access[filter] AND ({keywords})"

# 1. 检索
search = Entrez.esearch(db="pmc", term=search_term, retmax=100)
ids = Entrez.read(search)["IdList"]
print(f"找到 {len(ids)} 篇文章")
print("PMCID列表:", ids)

# 2. 下载
handle = Entrez.efetch(db="pmc", id=",".join(ids), retmode="xml")
xml_data = handle.read()
# 以二进制模式写入文件
with open("pmc_oa.xml", "wb") as f:
    f.write(xml_data)