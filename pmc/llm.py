# batch_paper_analyzer.py
from dashscope import Generation
import dashscope
import json
from pathlib import Path
import os

# 配置
dashscope.base_http_api_url = 'https://dashscope.aliyuncs.com/api/v1'
QWEN_API_KEY = "sk-033e8ab2d4ac43e1ada0a61de08c0d1e"

def extract_relevant_content(content, max_length=3000):
    """提取论文中的关键内容段落"""
    lines = content.split('\n')
    relevant_lines = []
    
    key_indicators = [
        "abstract", "introduction", "method", "data", "patient", "sample", "study", "trial",
        "目的", "方法", "数据", "患者", "样本", "研究", "试验", "队列", "数据库", "results", "result"
    ]
    
    for i, line in enumerate(lines):
        line_lower = line.lower().strip()
        
        if (len(line.strip()) > 30 and len(line.strip()) < 500) or \
           any(indicator in line_lower for indicator in key_indicators) or \
           (line_lower.startswith(('1.', '2.', '3.')) and len(line.strip()) > 20):
            
            relevant_lines.append(line)
            
            # 包含前后文
            for j in range(max(0, i-2), min(len(lines), i+3)):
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
        
        relevant_content = extract_relevant_content(content, 2500)
        
        prompt = f"""
        请仔细分析以下医学论文内容，提取核心研究想法和所有相关的数据集/患者群体信息：

        论文内容：
        {relevant_content}

        请按以下JSON格式回答：
        {{
            "core_idea": "用一句话概括论文的核心研究想法",
            "datasets": [
                {{
                    "name": "数据集/患者群体名称（如果没有明确名称，可以描述性命名）",
                    "description": "数据/患者/样本的详细描述",
                    "type": "数据类型（如：患者数据、影像数据、基因数据、临床试验数据等）",
                    "size": "数据规模（如：患者数量、样本量等）",
                    "source": "数据来源（如：某医院、公共数据库、多中心等）",
                    "characteristics": "数据特点（如：年龄范围、疾病分期、治疗方案等）"
                }}
            ],
            "research_method": "主要研究方法",
            "total_patients": "总患者数量（如果提及）"
        }}

        注意：
        1. 仔细查找论文中提到的所有数据集、患者群体或实验组
        2. 医学论文可能使用"患者队列"、"临床数据"、"病例资料"、"试验组"、"对照组"等词汇
        3. 如果有多个研究群体（如不同治疗组、不同医院的数据等），请分别列出
        4. 如果只有一个主要数据集，datasets数组应该只包含一个元素
        5. 回答必须是有效的JSON格式
        6. 如果某些信息未提及，可以留空或写"N/A"
        """
        
        messages = [
            {
                "role": "system", 
                "content": "你是一个专业的医学文献分析助手，擅长提取论文的核心研究想法和所有相关的数据集信息。请注意一篇论文可能涉及多个数据集或患者群体。"
            },
            {
                "role": "user", 
                "content": prompt
            }
        ]
        
        response = Generation.call(
            api_key=QWEN_API_KEY,
            model="qwen2-72b-instruct",
            messages=messages,
            result_format="message",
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

def batch_analyze_papers(txt_directory, output_directory="analysis_results", max_files=None):
    """批量分析论文文件"""
    # 创建输出目录
    output_path = Path(output_directory)
    output_path.mkdir(exist_ok=True)
    
    # 获取所有TXT文件
    txt_files = list(Path(txt_directory).glob("*.txt"))
    
    if max_files:
        txt_files = txt_files[:max_files]
    
    print(f"找到 {len(txt_files)} 个TXT文件，开始批量分析...")
    
    results = []
    
    for i, txt_file in enumerate(txt_files, 1):
        print(f"\n[{i}/{len(txt_files)}] 正在分析: {txt_file.name}")
        
        # 分析单个文件
        result = extract_paper_idea_and_datasets(txt_file)
        results.append(result)
        
        # 生成对应的JSON文件名
        json_filename = f"{txt_file.stem}_analysis.json"
        json_filepath = output_path / json_filename
        
        # 保存单个分析结果
        with open(json_filepath, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        if result['status'] == 'success':
            datasets = result.get('analysis', {}).get('datasets', [])
            print(f"  ✓ 分析完成，找到 {len(datasets)} 个数据集，结果保存到: {json_filename}")
        else:
            print(f"  ✗ 分析失败: {result.get('message', '未知错误')}")
    
    # 保存汇总结果
    summary_file = output_path / "batch_analysis_summary.json"
    with open(summary_file, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    
    print(f"\n批量分析完成！")
    print(f"详细结果保存在: {output_directory}")
    print(f"汇总结果保存在: {summary_file}")
    
    return results

def print_batch_summary(results):
    """打印批量分析摘要"""
    print("\n=== 批量分析摘要 ===")
    
    successful = [r for r in results if r['status'] == 'success']
    failed = [r for r in results if r['status'] == 'error']
    
    print(f"总文件数: {len(results)}")
    print(f"成功分析: {len(successful)}")
    print(f"分析失败: {len(failed)}")
    
    if successful:
        print("\n成功分析的文件:")
        for result in successful[:5]:  # 只显示前5个
            filename = Path(result['file']).name
            datasets = result.get('analysis', {}).get('datasets', [])
            print(f"  - {filename}: {len(datasets)} 个数据集")
    
    if failed:
        print("\n分析失败的文件:")
        for result in failed[:5]:  # 只显示前5个
            filename = Path(result['file']).name
            print(f"  - {filename}: {result.get('message', '未知错误')}")

# 使用示例
if __name__ == "__main__":
    # 批量分析论文文件
    txt_directory = r"C:\Users\yzx\Desktop\论文信息爬取\pmc\pmc_cancer"  # TXT文件目录
    output_directory = "analysis_results"  # 输出目录
    
    # 执行批量分析（限制处理前10个文件，避免API费用过高）
    results = batch_analyze_papers(txt_directory, output_directory, max_files=10)
    
    # 打印摘要
    print_batch_summary(results)
    
    print("\n批量分析完成！")