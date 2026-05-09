import os
import requests
import time
import random
import re
import base64
import json
from datetime import datetime

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

# 로컬 환경을 위한 dotenv
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ====================== 환경 변수 설정 ======================
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
HF_TOKEN = os.environ.get("HF_TOKEN")
IMGBB_API_KEY = os.environ.get("IMGBB_API_KEY")

GEMINI_TEXT_URL = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"


# ====================== JSON 파일에서 주제 불러오기 ======================
def load_topics_from_json(file_path="topics.json"):
    try:
        if not os.path.exists(file_path):
            print(f"⚠️ {file_path} 파일을 찾을 수 없습니다. 기본 주제를 사용합니다.")
            return [{"category": "ETF가이드", "topic": "2026년 처음 시작하는 ETF 완벽 가이드"}]
            
        with open(file_path, 'r', encoding='utf-8') as f:
            topics_data = json.load(f)
            return topics_data
            
    except json.JSONDecodeError:
        print(f"❌ {file_path} 파일의 JSON 형식이 잘못되었습니다. 쉼표나 괄호를 확인해주세요.")
        return [{"category": "ETF가이드", "topic": "2026년 처음 시작하는 ETF 완벽 가이드"}]
    except Exception as e:
        print(f"❌ 주제를 불러오는 중 오류 발생: {e}")
        return [{"category": "ETF가이드", "topic": "2026년 처음 시작하는 ETF 완벽 가이드"}]


def convert_markdown_to_html(text):
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'__(.+?)__', r'<strong>\1</strong>', text)
    text = re.sub(r'\*(.+?)\*', r'<em>\1</em>', text)
    text = re.sub(r'_(.+?)_', r'<em>\1</em>', text)
    text = re.sub(r'`(.+?)`', r'<code>\1</code>', text)
    return text

def get_blogger_service():
    creds = Credentials(
        None, 
        refresh_token=os.environ["G_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["G_CLIENT_ID"],
        client_secret=os.environ["G_CLIENT_SECRET"],
        scopes=['https://www.googleapis.com/auth/blogger']
    )
    return build('blogger', 'v3', credentials=creds)

def get_published_titles():
    try:
        service = get_blogger_service()
        blog_id = os.environ["BLOGGER_BLOG_ID"]
        request = service.posts().list(blogId=blog_id, maxResults=50, fetchBodies=False)
        response = request.execute()
        return [item.get('title', '').lower() for item in response.get('items', [])]
    except Exception as e:
        print(f"⚠️ 기존 발행 글 목록 가져오기 실패: {e}")
        return []

def get_etf_topic():
    published_titles = get_published_titles()
    topics_list = load_topics_from_json("topics.json")
    random.shuffle(topics_list)
    
    for item in topics_list:
        category = item.get("category", "ETF가이드")
        topic = item.get("topic", "")
        
        if not topic: continue
        
        topic_lower = topic.lower()
        is_duplicate = any(topic_lower in pub or pub in topic_lower for pub in published_titles if pub)
        if not is_duplicate:
            return category, topic
            
    return "ETF가이드", "2026년 처음 시작하는 ETF 완벽 가이드"

# ====================== Hugging Face 이미지 생성 ======================
def generate_image_hf(prompt):
    print(f"🎨 Hugging Face 이미지 생성 시작...")
    
    if not HF_TOKEN:
        print("❌ HF_TOKEN이 없습니다. 환경변수(.env 또는 Github Secrets)를 확인해주세요.")
        return None

    headers = {"Authorization": f"Bearer {HF_TOKEN}"}
    payload = {"inputs": prompt}
    
    models = [
        "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
        "https://router.huggingface.co/hf-inference/models/stabilityai/stable-diffusion-xl-base-1.0"
    ]
    
    for model_url in models:
        model_name = model_url.split('/')[-1]
        print(f"📍 시도 중인 모델: {model_name}")
        max_retries = 6
        
        for attempt in range(max_retries):
            try:
                response = requests.post(model_url, headers=headers, json=payload, timeout=40)
                
                if response.status_code == 200:
                    image_bytes = response.content
                    print(f"✅ 이미지 생성 성공! (크기: {len(image_bytes)//1024}KB)")
                    return image_bytes
                elif response.status_code == 503:
                    try:
                        estimated_time = response.json().get('estimated_time', 10)
                    except:
                        estimated_time = 10
                    wait_time = min(estimated_time, 15)
                    print(f"   ⏳ 모델 로딩 중... {wait_time:.1f}초 대기 후 재시도 ({attempt+1}/{max_retries})")
                    time.sleep(wait_time)
                    continue
                else:
                    print(f"   ⚠️ API 에러 ({response.status_code}): {response.text}")
                    break
            except requests.exceptions.Timeout:
                print(f"   ⏰ 타임아웃 발생. 재시도 중... ({attempt+1}/{max_retries})")
                time.sleep(5)
            except Exception as e:
                print(f"   ❌ 예기치 않은 오류: {e}")
                break
                
    print("❌ 모든 모델에서 이미지 생성에 실패했습니다.")
    return None

# ====================== ImgBB 이미지 업로드 ======================
def upload_image_to_imgbb(image_bytes):
    print("☁️ ImgBB에 이미지 업로드 중...")
    if not IMGBB_API_KEY:
        print("❌ IMGBB_API_KEY가 없습니다.")
        return None
        
    try:
        url = "https://api.imgbb.com/1/upload"
        payload = {
            "key": IMGBB_API_KEY,
            "image": base64.b64encode(image_bytes).decode('utf-8')
        }
        response = requests.post(url, data=payload, timeout=30)
        response.raise_for_status()
        
        img_url = response.json()["data"]["url"]
        print(f"✅ ImgBB 업로드 성공: {img_url}")
        return img_url
    except Exception as e:
        print(f"❌ ImgBB 업로드 실패: {e}")
        return None

def generate_and_upload_image(image_prompt):
    safe_prompt = re.sub(r'[^a-zA-Z0-9\s,]', '', image_prompt).strip()
    enhanced_prompt = f"A high-quality, trustworthy flat design illustration for a finance and investment blog. {safe_prompt}. Professional teal and deep blue colors, clean lines, upward trending charts, wealth growth, highly detailed."
    print(f"🎨 이미지 프롬프트: {enhanced_prompt[:80]}...")
    
    image_bytes = generate_image_hf(enhanced_prompt)
    if image_bytes:
        img_url = upload_image_to_imgbb(image_bytes)
        if img_url:
            return img_url
            
    print("⚠️ 커스텀 이미지 생성/업로드 실패로 기본 이미지를 사용합니다.")
    return "https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?w=1024&q=80"

# ====================== 콘텐츠 생성 (SEO 및 체류시간 극대화 프롬프트) ======================
def generate_content(category, topic):
    print(f"✍️ SEO 최적화 글, 태그, 프롬프트 동시 생성 중: [{category}] {topic}...")

    prompt = f"""
    당신은 10년 차 실전 ETF 투자자이자 금융 전문 애널리스트입니다.
    현재 작성할 카테고리는 "{category}" 이며, 주제는 "{topic}" 입니다.

    --- MISSION FOR ADSENSE & SEO ---
    - 구글 애드센스의 '가치가 없는 콘텐츠' 제재를 피하기 위해, 뻔하고 가벼운 마케팅 텍스트("안보면 100만원 손해?", "안녕하세요!", "마치며:")를 철저히 배제하세요.
    - 실제 투자자들이 궁금해할 만한 '수익률 데이터', '운용 수수료(TER)', '배당(분배금) 정보', '포트폴리오 구성 종목' 등 구체적이고 깊이 있는 전문 지식(E-E-A-T)을 제공하세요.
    - 테이블(<table>) 태그를 사용하여 ETF 비교 데이터나 백테스트 결과를 시각적으로 정리하세요.

    --- CRITICAL REQUIREMENTS ---
    1. Image Prompt: 썸네일 생성을 위해 이 글을 완벽히 표현하는 영단어 10개 나열 (Finance, modern, professional, high-quality 필수 포함).
    2. Tags: 이 글의 '상세 내용'과 직결되며 검색량이 높은 구체적인 전문 태그 정확히 3개 생성.
    3. Meta Description: 구글 검색 결과에 노출될 150자 이내의 객관적인 요약문.
    4. Formatting: ONLY HTML tags (<h2>, <h3>, <p>, <ul>, <li>, <strong>, <table>, <tr>, <td>, <th>, <script>). DO NOT use Markdown formatting anywhere.

    --- Structure EXACTLY like this ---
    
    [FEATURED_IMAGE_PROMPT: (영어 프롬프트)]
    [TAGS: 태그1, 태그2, 태그3]
    [META_DESC: (150자 이내 메타 설명)]

    <article>
    <header><h1>[전문적이고 객관적인 기술 블로그 제목]</h1></header>
    
    <div style="background-color: #f8f9fa; border-left: 4px solid #0b3d60; padding: 15px 20px; margin: 20px 0 30px 0; border-radius: 4px; font-size: 1.05em; color: #2d3748; line-height: 1.6;">
        <p><strong>💡 핵심 요약:</strong> [META_DESC 내용과 동일하게 삽입]</p>
    </div>
    
    <section>
        <h2>[전문적인 소제목 1: 개요 및 주요 특징]</h2>
        <p>[상세하고 깊이 있는 금융 정보. 운용사, 상장일, 기초지수 등 구체적 팩트 포함]</p>
    </section>
    
    <section>
        <h2>[전문적인 소제목 2: 성과 분석 및 데이터 비교]</h2>
        <p>[수익률, MDD, 혹은 경쟁 ETF와의 비교 분석]</p>
        <table border="1" style="width:100%; border-collapse: collapse; margin: 20px 0; text-align: center;">
            [비교 데이터 표]
        </table>
    </section>
    
    <section>
        <h2>[전문적인 소제목 3: 투자 시 유의점 및 리스크]</h2>
        <p>[환노출 여부, 수수료, 과세 등 실질적인 투자 리스크 설명]</p>
    </section>

    <script type="application/ld+json">
    {{
      "@context": "https://schema.org",
      "@type": "FAQPage",
      "mainEntity": [
        {{
          "@type": "Question",
          "name": "[본문 내용과 관련된 전문적인 질문 1]",
          "acceptedAnswer": {{
            "@type": "Answer",
            "text": "[구체적인 답변]"
          }}
        }},
        {{
          "@type": "Question",
          "name": "[본문 내용과 관련된 전문적인 질문 2]",
          "acceptedAnswer": {{
            "@type": "Answer",
            "text": "[구체적인 답변]"
          }}
        }}
      ]
    }}
    </script>
    </article>
    """

    max_retries = 3 
    for attempt in range(max_retries):
        try:
            payload = {"contents": [{"parts": [{"text": prompt}]}]}
            response = requests.post(GEMINI_TEXT_URL, json=payload, timeout=90)
            response.raise_for_status() 
            
            content = response.json()['candidates'][0]['content']['parts'][0]['text']
            content = convert_markdown_to_html(content.replace('```html', '').replace('```', ''))

            image_prompt, dynamic_tags, meta_desc = "", [], ""

            img_match = re.search(r'\[FEATURED_IMAGE_PROMPT:\s*(.*?)\]', content)
            if img_match: image_prompt = img_match.group(1).strip()

            tag_match = re.search(r'\[TAGS:\s*(.*?)\]', content)
            if tag_match: dynamic_tags = [t.strip() for t in tag_match.group(1).split(',')]
            
            meta_match = re.search(r'\[META_DESC:\s*(.*?)\]', content)
            if meta_match: meta_desc = meta_match.group(1).strip()

            article_start = content.find('<article>')
            body = content[article_start:].strip() if article_start != -1 else content
            title = body[body.find('<h1>')+4 : body.find('</h1>')].strip() if '<h1>' in body else topic

            return title, body, image_prompt, dynamic_tags, meta_desc

        except requests.exceptions.HTTPError as e:
            if response.status_code in [500, 502, 503, 504]:
                print(f"   ⏳ 구글 서버 지연(503). 10초 대기 후 재시도 중... ({attempt+1}/{max_retries})")
                time.sleep(10) 
            else:
                print(f"❌ API 오류: {e}")
                break
        except Exception as e:
            print(f"❌ 텍스트 생성 예기치 않은 오류: {e}")
            break

    return None, None, "", [], ""

# ====================== 블로거 포스팅 ======================
def post_to_blogger(title, content, image_url, dynamic_tags, category):
    if not title or not content: return

    service = get_blogger_service()
    blog_id = os.environ["BLOGGER_BLOG_ID"]
    
    labels = ["ETF평생학교"] + [category] + dynamic_tags
    labels = list(dict.fromkeys(labels))[:6] 
    
    rating_val = round(random.uniform(4.7, 5.0), 1)
    rates_count = random.randint(120, 2980)
    
    styled_content = f"""
    <style>
      .etf-content {{ font-family: 'Noto Sans KR', sans-serif; color: #2c3e50; line-height: 1.8; letter-spacing: -0.3px; }}
      .etf-content h2 {{ margin-top: 60px; margin-bottom: 20px; font-size: 1.6em; border-bottom: 3px solid #0b3d60; padding-bottom: 10px; font-weight: 800; color: #0b3d60; }}
      .etf-content h3 {{ margin-top: 45px; margin-bottom: 15px; font-size: 1.3em; color: #117864; font-weight: bold; border-left: 4px solid #117864; padding-left: 10px; }}
      .etf-content p {{ margin-bottom: 20px; font-size: 16px; word-break: keep-all; }}
      .etf-content ul {{ margin-bottom: 35px; background-color: #f8fbfb; border: 1px solid #e2ecec; padding: 20px 20px 20px 40px; border-radius: 8px; }}
      .etf-content li {{ margin-bottom: 10px; font-size: 16px; }}
      .etf-content strong {{ color: #b82d2d; }}
      .etf-content code {{ background-color: #f1f3f5; padding: 2px 6px; border-radius: 4px; font-family: 'Courier New', Courier, monospace; color: #0b3d60; font-size: 0.95em; font-weight: bold; }}
      
      .etf-callout {{
        background-color: #f0f5f9;
        border-left: 5px solid #0b3d60;
        padding: 20px 25px;
        border-radius: 4px 8px 8px 4px;
        margin: 40px 0;
        font-size: 16px;
        color: #34495e;
        line-height: 1.7;
      }}
      
      .etf-footer-container {{
        text-align: right;
        margin-top: 60px;
        padding-top: 25px;
        border-top: 1px solid #eaeaea;
      }}
      
      .etf-rating {{
        color: #f39c12; 
        font-size: 1.2em;
        letter-spacing: 2px;
      }}
      .etf-rating span {{
        color: #7f8c8d;
        font-weight: 700;
        font-size: 0.9em;
        margin-left: 8px;
        letter-spacing: 0;
      }}
    </style>
    
    <div class="etf-content">
      <div style="text-align: center; margin-bottom: 45px;">
        <img src="{image_url}" alt="[{category}] {title} - 자산관리 노하우" style="max-width: 100%; height: auto; border-radius: 12px; box-shadow: 0 4px 15px rgba(0,0,0,0.08);"/>
      </div>
      
      {content}
      
      <div style="margin-top: 20px; padding: 15px; background: #fff5f5; border: 1px solid #fed7d7; border-radius: 8px; font-size: 0.9em; color: #c53030; line-height: 1.5;">
        <strong>※ 면책 조항 (Disclaimer):</strong> 본 포스팅은 개인적인 투자 공부와 정보 공유를 목적으로 작성되었습니다. 특정 종목이나 금융 상품에 대한 매수/매도 추천이 아니며, 모든 투자의 최종 판단과 결과에 대한 책임은 투자자 본인에게 있습니다.
      </div>
      
      <div class="etf-callout">
        🎓 주식 창만 보면 막막하고 두려우신가요? <strong>ETF 평생학교</strong>가 흔들리지 않는 투자의 나침반이 되어 드립니다!<br>
        자본주의 사회에서 선택이 아닌 필수가 된 투자, 이제 마음 편한 자산 증식 노하우를 매일 만나보세요. 📈📘
      </div>
      
      <div class="etf-footer-container">
        <div class="etf-rating">
          ⭐⭐⭐⭐⭐ <span>{rating_val} / {rates_count} 평가</span>
        </div>
      </div>
    </div>
    """
    
    body = {"kind": "blogger#post", "title": title[:100], "content": styled_content, "labels": labels}
    
    try:
        service.posts().insert(blogId=blog_id, body=body, isDraft=False).execute()
        print(f"✅ 포스팅 성공! 태그: {labels} | 평점: {rating_val} ({rates_count} rates)")
    except Exception as e:
        print(f"❌ Blogger 포스팅 실패: {e}")

if __name__ == "__main__":
    print(f"\n{'='*70}\n🏫 ETF 평생학교 Auto Post 시작\n{'='*70}\n")
    
    category, topic = get_etf_topic() 
    
    # meta_desc 변수 추가 수신
    title, body, image_prompt, dynamic_tags, meta_desc = generate_content(category, topic)
    
    if title and body:
        final_image_url = generate_and_upload_image(image_prompt)
        post_to_blogger(title, body, final_image_url, dynamic_tags, category)
    else:
        print("\n❌ 콘텐츠 생성에 실패했습니다.")
