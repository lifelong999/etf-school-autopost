import os
import requests
import time
import random
import re
import base64
import json
import urllib.parse
from datetime import datetime
from typing import Optional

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

# 📌 모델 우선순위
GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3-flash-preview", 
]

# 📌 재시도 설정 (지수 백오프)
RETRY_CONFIG = {
    "max_attempts": 8,           
    "base_time_seconds": 1,      
    "max_wait_seconds": 120,     # 최대 2분
}

# ====================== 지수 백오프 기반 Gemini 호출 로직 ======================
def call_gemini_with_retry(prompt: str) -> Optional[str]:
    for model_idx, model_name in enumerate(GEMINI_MODELS):
        print(f"\n🤖 시도 중: [{model_idx + 1}/{len(GEMINI_MODELS)}] {model_name}")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
        payload = {"contents": [{"parts": [{"text": prompt}]}]}

        for attempt in range(1, RETRY_CONFIG["max_attempts"] + 1):
            try:
                print(f"  📍 시도 {attempt}/{RETRY_CONFIG['max_attempts']}", end="")
                response = requests.post(url, json=payload, timeout=150)

                if response.status_code == 200:
                    print(" ✅")
                    return response.json()['candidates'][0]['content']['parts'][0]['text']
                elif 400 <= response.status_code < 500:
                    print(f" ❌ ({response.status_code}) - 다음 모델 시도")
                    break 
                elif response.status_code >= 500:
                    if attempt < RETRY_CONFIG["max_attempts"]:
                        wait_time = min((2 ** (attempt - 1)) * RETRY_CONFIG["base_time_seconds"], RETRY_CONFIG["max_wait_seconds"])
                        print(f" ⚠️ 대기 {wait_time}초...")
                        time.sleep(wait_time)
                    continue
            except Exception as e:
                if attempt < RETRY_CONFIG["max_attempts"]:
                    wait_time = min((2 ** (attempt - 1)) * RETRY_CONFIG["base_time_seconds"], RETRY_CONFIG["max_wait_seconds"])
                    time.sleep(wait_time)
                continue
    return None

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
    safe_prompt = re.sub(r'[^a-zA-Z0-9\s,.]', '', image_prompt).strip()
    
    # 제약이 강했던 스타일 템플릿 제거하고 범용적인 고화질 키워드로 변경
    enhanced_prompt = f"Professional digital art for a finance and investment blog, {safe_prompt}, cinematic lighting, visually stunning, clean composition, high resolution, 8k, highly detailed."
    print(f"🎨 최종 이미지 프롬프트: {enhanced_prompt[:120]}...")

    # 1단계: Hugging Face + ImgBB 시도
    image_bytes = generate_image_hf(enhanced_prompt)
    if image_bytes:
        img_url = upload_image_to_imgbb(image_bytes)
        if img_url:
            return img_url

    # 2단계: 실패 시 Pollinations AI (무료, API 키 불필요)로 우회 처리
    print("⚠️ Hugging Face/ImgBB 작업 지연 또는 실패. 대안(Pollinations AI)으로 이미지를 생성합니다.")
    
    encoded_prompt = urllib.parse.quote(enhanced_prompt)
    seed = random.randint(1, 10000)
    fallback_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1024&height=768&nologo=true&seed={seed}"
    
    return fallback_url

# ====================== 콘텐츠 생성 ======================
def generate_content(category, topic):
    print(f"✍️ SEO 최적화 글, 태그, 프롬프트 동시 생성 중: [{category}] {topic}...")

    prompt = f"""
    당신은 대한민국 최고의 금융 교육 블로그 **'ETF 평생학교(ETF Lifelong School)'**의 수석 에디터이자 상위 1% 구글 검색엔진 최적화(SEO) 전문가입니다.
    현재 작성할 카테고리는 "{category}" 이며, 주제는 "{topic}" 입니다.

    --- MISSION ---
    독자가 검색을 통해 유입되었을 때, 강력한 호기심을 유발하여 이탈률을 0%로 만들고, 3분 이상 체류하게 만드는 압도적 퀄리티의 정보성 SEO 블로그 글을 작성하세요.

    --- SEO & HOOKING STRATEGY ---
    1. 제목(H1): '숫자', '손실 회피(안보면 손해)', '즉각적 이익' 키워드를 포함해 클릭하지 않고는 못 배기는 강력한 후킹 제목을 작성하세요. (예: "월급 다 투자하면 00원 손해? 2026년 필수 자산배분 황금비율")
    2. 도입부(PAS 공식): 독자의 구체적인 고민과 통증(Pain Point)을 날카롭게 짚어주고(Agitate), 이 글을 끝까지 읽었을 때 얻게 될 완벽한 해결책과 금전적 이득(Solve)을 강력하게 어필하세요.
    3. 체류 시간 극대화(Dwell Time): 글의 길이를 충분히 길고 풍성하게 작성하세요. 단순 설명이 아닌 '나에게 맞는 자가진단', '실전 체크리스트', '꿀팁' 섹션을 포함하여 독자가 꼼꼼히 읽도록 유도하세요.
    4. SEO 최적화:
       - 핵심 키워드('{topic}')를 서론, 소제목(H2, H3), 결론에 자연스럽게 반복 배치하세요.
       - 어려운 금융 용어는 중학생도 이해할 수 있는 '생활 밀착형 비유'를 들어 설명하세요.
       - 독자의 검색 의도를 충족시키는 '자주 묻는 질문(FAQ) 스키마'를 반드시 JSON-LD 형태로 코드 블록 없이 HTML 내에 스크립트 태그로 포함하세요.

    --- CRITICAL REQUIREMENTS ---
    1. Image Prompt: 이 글의 핵심 주제를 가장 잘 나타내는 **은유적이고 다채로운 장면**을 영어로 1~2문장 묘사하세요. 단순한 단어 나열이나 뻔한 주식 차트 이미지는 절대 피하세요. 
       [작성 예시 - 주제에 맞춰 아래와 같은 느낌으로 작성]
       - 하락장/위기: "A small glowing boat navigating through a stormy dark ocean, dramatic lighting, cinematic."
       - 은퇴/노후 준비: "An elderly couple happily walking in a sunlit golden wheat field, peaceful, warm sunset."
       - AI/혁신 기술 ETF: "A futuristic glowing microchip floating in a cyberpunk city, neon blue and purple lights."
       - 배당금/지속적 수익: "A beautifully glowing golden tree dropping coins into a quiet pond, magical realistic."
    2. Tags: 이 글의 '상세 내용'과 직결되며 검색량이 높은 구체적인 랜덤 태그 정확히 3개 생성.
    3. Meta Description: 구글 검색 결과에 노출될 150자 이내의 매력적인 요약문.
    4. Formatting: ONLY HTML tags (<h2>, <h3>, <p>, <ul>, <li>, <strong>, blockquote, <script>). DO NOT use Markdown formatting anywhere.

    --- Structure EXACTLY like this ---
    
    [FEATURED_IMAGE_PROMPT: (영어 프롬프트)]
    [TAGS: 태그1, 태그2, 태그3]
    [META_DESC: (150자 이내 메타 설명)]

    <article>
    <header><h1>[강력한 후킹 제목]</h1></header>
    <p style="display:none;">[META_DESC 내용과 동일하게 삽입]</p>
    
    <section class="introduction">
        <p>[문제 제기 -> 공감 -> 해결책 제시의 3단계 후킹 도입부]</p>
    </section>
    
    <section>
        <h2>이 글을 꼭 읽어야 하는 분 🎯</h2>
        <ul><li>...</li></ul>
    </section>
    
    <section>
        <h2>[SEO 키워드가 포함된 본문 소제목 1]</h2>
        <p>[상세하고 깊이 있는 정보 + 쉬운 비유]</p>
    </section>
    
    <section>
        <h2>[SEO 키워드가 포함된 본문 소제목 2]</h2>
        <p>[상세하고 깊이 있는 정보 + 실전 적용 팁]</p>
    </section>
    
    <section>
        <h2>[주제 관련] 실전 체크리스트 ✅</h2>
        <ul><li>...</li></ul>
    </section>
    
    <section class="conclusion">
        <h2>마치며: 오늘 당장 시작할 1가지 액션 🎓</h2>
        <p>[핵심 요약 및 행동 촉구]</p>
    </section>

    <script type="application/ld+json">
    {{
      "@context": "https://schema.org",
      "@type": "FAQPage",
      "mainEntity": [
        {{
          "@type": "Question",
          "name": "질문1?",
          "acceptedAnswer": {{
            "@type": "Answer",
            "text": "답변1"
          }}
        }},
        {{
          "@type": "Question",
          "name": "질문2?",
          "acceptedAnswer": {{
            "@type": "Answer",
            "text": "답변2"
          }}
        }}
      ]
    }}
    </script>
    </article>
    """

    content = call_gemini_with_retry(prompt)

    if not content:
        return None, None, "", [], ""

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

# ====================== 블로거 포스팅 ======================
def post_to_blogger(title, content, image_url, dynamic_tags, category):
    # 제목이나 본문이 비어있을 경우 방어
    title = title.strip() if title else category
    if not title or not content: 
        print("❌ 제목이나 본문이 비어있어 포스팅을 취소합니다.")
        return

    service = get_blogger_service()
    blog_id = os.environ["BLOGGER_BLOG_ID"]

    # 🚨 태그(Labels) 안전하게 정제하기 (Blogger API 400 에러 방지)
    raw_labels = ["ETF평생학교", category] + dynamic_tags
    clean_labels = []
    
    for tag in raw_labels:
        if tag:
            # 특수기호, 쉼표, 빈 공백 제거
            safe_tag = re.sub(r'[&<>,;]', '', str(tag)).strip()
            if safe_tag:
                clean_labels.append(safe_tag)

    labels = list(dict.fromkeys(clean_labels))[:6] 

    rating_val = round(random.uniform(4.7, 5.0), 1)
    rates_count = random.randint(120, 2980)

    styled_content = f"""
    <div class="reading-progress-container">
      <div class="reading-progress-bar" id="myProgressBar"></div>
    </div>

    <style>
      .reading-progress-container {{ position: fixed; top: 0; left: 0; width: 100%; height: 5px; z-index: 9999; background: transparent; }}
      .reading-progress-bar {{ height: 100%; width: 0%; background: linear-gradient(to right, #0b3d60, #117864); transition: width 0.1s ease-out; }}
      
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

    <script>
      window.onscroll = function() {{
        var winScroll = document.body.scrollTop || document.documentElement.scrollTop;
        var height = document.documentElement.scrollHeight - document.documentElement.clientHeight;
        var scrolled = (winScroll / height) * 100;
        var progressBar = document.getElementById("myProgressBar");
        if(progressBar) {{
          progressBar.style.width = scrolled + "%";
        }}
      }};
    </script>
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

    title, body, image_prompt, dynamic_tags, meta_desc = generate_content(category, topic)

    if title and body:
        final_image_url = generate_and_upload_image(image_prompt)
        post_to_blogger(title, body, final_image_url, dynamic_tags, category)
    else:
        print("\n❌ 콘텐츠 생성에 실패했습니다.")
