from Bio import Entrez
Entrez.email = "fanqieren123@gmail.com"

# 检索
handle = Entrez.esearch(db="pubmed", term="myocardial infarction AND machine learning", retmax=5)
ids = Entrez.read(handle)["IdList"]

# 拉取详情
handle = Entrez.efetch(db="pubmed", id=",".join(ids), rettype="medline", retmode="text")
print(handle.read())
