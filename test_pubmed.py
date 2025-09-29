import requests
from bs4 import BeautifulSoup

# Step 1: Search PubMed
search_url = "https://pubmed.ncbi.nlm.nih.gov/?term=cancer"
print("正在搜索文章...")

search_response = requests.get(search_url)
print(f"搜索响应状态码: {search_response.status_code}")

search_soup = BeautifulSoup(search_response.text, 'html.parser')

# Step 2: Extract article IDs
articles = search_soup.find_all('article')
print(f"找到 {len(articles)} 篇文章")

article_ids = []
for tag in articles:
    if tag.get('data-article-id'):
        article_ids.append(tag['data-article-id'])

print(f"提取到 {len(article_ids)} 个文章ID: {article_ids}")

# Step 3: Download articles
for article_id in article_ids:
    print(f"正在处理文章 {article_id}...")
    
    fetch_url = f"https://pubmed.ncbi.nlm.nih.gov/{article_id}/"
    fetch_response = requests.get(fetch_url)
    
    if fetch_response.status_code == 200:
        fetch_soup = BeautifulSoup(fetch_response.text, 'html.parser')
        
        # Extract necessary information
        title_tag = fetch_soup.find('h1', class_='heading-title')
        abstract_tag = fetch_soup.find('div', class_='abstract')
        
        if title_tag and abstract_tag:
            title = title_tag.text.strip()
            abstract = abstract_tag.text.strip()
            
            # Save to file
            with open(f"article_{article_id}.txt", "w", encoding='utf-8') as file:
                file.write(f"Title: {title}\nAbstract: {abstract}\n")
            print(f"文章 {article_id} 保存成功")
        else:
            print(f"无法找到文章 {article_id} 的标题或摘要")
    else:
        print(f"获取文章 {article_id} 失败，状态码: {fetch_response.status_code}")