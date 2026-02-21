import requests
from bs4 import BeautifulSoup
import json
import os
import re
import time
import random
import argparse
import logging
import csv
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin
import unicodedata

BASE_URL = "https://www.vinmec.com"
INDEX_URL = "https://www.vinmec.com/vie/tra-cuu-benh/{letter}/"
LETTERS = "abcdefghijklmnopqrstuvwxyz"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

URL_PATTERN = re.compile(
    r"https?://[^\s),\]\"'<>]+|www\.[^\s),\]\"'<>]+", re.IGNORECASE
)
BULLET_PREFIX = re.compile(r"^[•\-\*\+\u2022\u2023\u25E6\u2043\u2219]+\s*")
SECTION_HEADER_NOISE = re.compile(
    r"^(Tổng quan bệnh|Nguyên nhân bệnh|Triệu chứng bệnh|"
    r"Đối tượng nguy cơ bệnh|Phòng ngừa bệnh|"
    r"Các biện pháp chẩn đoán bệnh|Các biện pháp điều trị bệnh)"
    r"\s+.{0,50}$",
    re.MULTILINE | re.IGNORECASE,
)
SYMPTOM_SPLIT = re.compile(r"[,;]\s*|\.\s+")

LEADING_CONNECTORS = re.compile(
    r"^(kèm theo|kèm|bao gồm|bị|có|với|gồm|như|do|và|hoặc|hay|gây|"
    r"dẫn đến|gây ra|làm|được|từ|trong đó|ngoài ra|bên cạnh đó|thêm vào đó|cùng với|nhất là)\s+",
    re.IGNORECASE,
)

GENERIC_NOISE = {
    "một số trường hợp", "một số người", "bệnh nhân", "người bệnh",
    "các triệu chứng khác", "các dấu hiệu khác", "các yếu tố khác",
    "ngoài ra", "bên cạnh đó", "tùy thuộc", "tùy theo",
    "điều này", "không rõ nguyên nhân", "chưa rõ nguyên nhân",
    "các biến chứng", "biến chứng", "nhiều nguyên nhân khác nhau",
    "một số nguyên nhân", "một số triệu chứng", "nguyên nhân khác",
    "các phương pháp", "một số phương pháp",
    "sẽ cần thông qua bệnh sử", "bệnh sử",
    "dựa vào tiền sử bệnh lý", "tiền sử bệnh",
    # Interrogative / meaningless fragments
    "thế nào", "như thế nào", "ra sao", "ở đâu", "bao lâu",
    "khi nào", "tại sao", "như vậy", "như vậy thì",
    "nhiều chuyên gia đồng ý rằng", "nguyên nhân bệnh still",
    "và nhiều hơn nữa", "và các yếu tố khác",
    "trong thời gian dài", "trong một thời gian",
}
BODY_PARTS_ONLY = {
    "đầu gối", "khuỷu tay", "ngón chân", "ngón tay", "bàn tay", "bàn chân",
    "cổ tay", "cổ chân", "vai", "ngón chân hoặc môi", "lòng bàn tay",
    "niêm mạc", "lưng", "cánh tay", "đùi", "bụng", "ngực", "cổ",
    "hông", "mắt cá chân", "mũi", "tai", "miệng", "môi",
    "trán", "má", "cằm", "họng", "nách", "bẹn", "háng",
    "xương", "khớp", "da", "lưỡi", "răng", "mông",
    "cẳng chân", "bắp chân", "bắp tay", "cẳng tay",
    "nếp nhăn", "lòng bàn chân",
}

META_TEXT_PATTERNS = re.compile(
    r"(thể liệt kê|như sau|bao gồm các|có thể kể đến|cụ thể như|"
    r"về điều trị|về phòng ngừa|về chẩn đoán|về nguyên nhân|"
    r"kết quả là|là những thành phần|giúp cấu thành|"
    r"dưới đây là|trên đây là|sau đây là|ở trên là|ở dưới là|"
    r"gồm có|có thể bao gồm|một số dấu hiệu|"
    r"đặc trưng bởi|được đặc trưng|một phần của|"
    r"cần lưu ý rằng|cần biết rằng|nên biết rằng|"
    r"không ngoại trừ|cũng không ngoại trừ|"
    r"có thể xuất hiện|trước khi bước sang|"
    r"có các triệu chứng|là một dạng|là một bệnh|"
    r"màng này có thể|các cơ này có thể|quá trình phục hồi|"
    r"độc tố cũng có thể|nhưng quá trình|tại vị trí đó|"
    r"vi khuẩn và các chất|các chất khác|chất gọi là|"
    r"tích tụ trong cơ thể|cũng được bài tiết|"
    r"tổn thương tim do|tổn thương thần kinh|"
    r"ra các biến chứng|có thể cản trở)",
    re.IGNORECASE,
)

FRAGMENT_NOISE = re.compile(
    r"^(chấn thương hoặc bệnh tật|là những thành phần.*|kết quả là.*|"
    r"về điều trị.*|về chẩn đoán.*|thể liệt kê.*|một phần của.*|"
    r"một dạng rối loạn.*|các dấu hiệu khác như.*|"
    r"những dấu hiệu và triệu chứng.*|các triệu chứng.*bao gồm|"
    r"có thể cảm thấy.*|bệnh nhân bị.*|người bệnh bị.*|"
    r"tùy thuộc vào.*|trong (nhiều|một số) trường hợp.*|"
    r"đối với những trường hợp.*|cần được điều trị.*|"
    r"chẳng hạn như cơ tim|chẳng hạn như.*|"
    r"các cơ này.*|màng này.*|vi khuẩn và.*|"
    r"tại vị trí đó|độc tố cũng có thể.*|nhưng quá trình.*|"
    r"tổn thương .* do.*|ra các biến chứng.*|"
    r"một chất gọi là.*|tích tụ trong.*|cũng được bài tiết.*|"
    r"khiến sụn và da.*)$",
    re.IGNORECASE,
)
DESCRIPTIVE_PATTERNS = re.compile(
    r"(để chẩn đoán|bác sĩ sẽ|cần phải|sẽ được|thường được|"
    r"có thể bao gồm|nên đi khám|liên hệ bác sĩ|bác sĩ có thể|"
    r"bác sĩ thường|người bệnh cần|bệnh nhân cần|bệnh nhân nên|"
    r"người bệnh nên|cần lưu ý|lưu ý rằng)",
    re.IGNORECASE,
)

HEADING_BLACKLIST = {
    "nguyên nhân", "triệu chứng", "điều trị", "phòng ngừa", "tổng quan",
    "chẩn đoán", "nguy cơ", "biến chứng", "lưu ý", "tiên lượng",
    "phương pháp điều trị", "phương pháp chẩn đoán",
    "nguyên nhân gây bệnh", "triệu chứng bệnh", "phòng ngừa bệnh",
    "điều trị bệnh", "chẩn đoán bệnh", "đối tượng nguy cơ",
    "nguyên nhân cơ học", "nguyên nhân hóa học", "nguyên nhân bệnh lý",
    "nguyên nhân sinh lý", "nguyên nhân tại chỗ", "nguyên nhân toàn thân",
    "yếu tố nguy cơ", "các yếu tố nguy cơ", "đường lây truyền",
    "biện pháp phòng ngừa", "biện pháp điều trị", "cách điều trị",
    "cách phòng ngừa", "phân loại", "nguyên nhân chính",
}

VINMEC_AD_PATTERN = re.compile(
    r"(vinmec|bài viết|xem thêm bài|đọc thêm bài|chi tiết tại|"
    r"tham khảo thêm|link nguồn|gói khám|gói tư vấn|"
    r"đặt lịch khám|đăng ký khám|liên hệ hotline|"
    r"gọi tổng đài|tổng đài tư vấn)",
    re.IGNORECASE,
)

ARTICLE_TITLE_NOISE = re.compile(
    r"^(Dấu hiệu|Nhận diện|Nhận biết|Tìm hiểu|Cách (điều trị|phòng ngừa|chẩn đoán|chữa|xử lý)|"
    r"Phương pháp|Nguyên nhân (và|gây)|Triệu chứng (và|của)|"
    r"Khi nào cần|Các (bệnh lý|loại)|Sự nguy hiểm|Những điều cần biết|"
    r"Hướng dẫn|Lưu ý khi|Bí quyết|Mẹo|Cảnh báo|Giải đáp|"
    r"Tổng quan|Cấu tạo|Những thắc mắc|"
    r"Bệnh .{2,30} là gì|.{2,40} bạn nên biết|"
    r"\d+ nhóm .{5,40} thường gặp|"
    r"Các bệnh .{2,30} thường gặp|"
    r"Biến chứng .{2,40} (thường gặp|phổ biến)|"
    r"Một số biến chứng thường gặp|"
    r"Thực quản dài bao nhiêu|"
    r"Viêm ruột hoại tử)",
    re.IGNORECASE,
)

MANUAL_SYMPTOMS = {
    "Áp xe thận": "sốt kèm ớn lạnh, run rẩy, đổ mồ hôi quá nhiều, đau bụng, tiểu đau, nước tiểu có máu, hạ huyết áp, da nhợt nhạt, nhịp tim nhanh, sụt cân",
    "Áp xe": "khối phồng dưới da đỏ sưng nề, nóng đau, sốt, mệt mỏi, sốt cao, rét run, ớn lạnh, đau tức tại vị trí áp xe",
    "Bại liệt": "sốt cao, đau đầu, mất ngủ, rát cổ họng, buồn nôn, nôn mửa, táo bón hoặc tiêu chảy, cứng cổ, liệt mềm cấp, mất cảm giác và vận động",
    "Bệnh giác mạc chóp": "giảm thị lực, nhìn mờ, loạn thị, giác mạc biến dạng hình chóp, nhạy cảm với ánh sáng",
    "Chấn thương dây chằng chéo sau": "đau nhẹ đến vừa ở đầu gối, đi khập khiễng, sưng khớp gối, cảm giác khớp gối bị lỏng, đau đầu gối tăng dần theo thời gian",
    "Do Nocardia": "đau ngực khi thở, ho ra máu, sốt, đổ mồ hôi về đêm, giảm cân, đau đầu, nôn mửa, động kinh, da bị lở loét, da bị sưng tấy đỏ",
    "Hội chứng Crouzon": "hình dạng khuôn mặt bất thường, trán dô, mắt lồi, hai mắt cách xa nhau, hàm trên giảm sản, tăng áp lực nội sọ, nhức đầu, tràn dịch não, giảm thị lực, khiếm thính",
    "Hội chứng DiGeorge": "dị tật tim bẩm sinh, suy giảm miễn dịch, hạ canxi máu, chậm phát triển thể chất, rối loạn phát triển ngôn ngữ",
    "Hội chứng Klinefelter": "vô sinh, phát triển ngực ở nam giới, tinh hoàn nhỏ, cơ bắp yếu, chiều cao lớn bất thường, rối loạn phát triển ngôn ngữ và xã hội",
    "Hôi miệng": "hơi thở có mùi khó chịu",
    "Liệt dương": "dương vật không cương cứng hoặc cương không đủ cứng, thời gian cương cứng ngắn, xuất tinh sớm, ham muốn giảm dần, mất khoái cảm khi quan hệ",
    "Nhau cài răng lược": "xuất huyết âm đạo trong tam cá nguyệt cuối, bánh nhau không tách rời thành tử cung sau sinh",
    "Rối loạn lưỡng cực": "giai đoạn trầm cảm nặng, giai đoạn hưng cảm hoặc hưng cảm nhẹ, thay đổi tâm trạng đột ngột, giảm hoạt động nặng",
    "Tắc mạch ối": "suy hô hấp đột ngột, tím tái, tụt huyết áp, choáng, phù phổi, lú lẫn, mất ý thức, co giật, chảy máu dữ dội, đờ tử cung, sốc mất máu",
    "Tắc ống dẫn tinh": "tinh hoàn bị thu hẹp, cảm giác bất thường khi sờ nắn mào tinh hoàn hoặc ống dẫn tinh, vô sinh, không thể có con dù quan hệ bình thường",
    "Tắc ống phóng tinh": "vô sinh, rất ít hoặc không có tinh dịch khi xuất tinh, đau vùng xương chậu sau xuất tinh",
    "Tắc ruột sơ sinh": "bụng chướng, nôn, không đi tiêu được, thức ăn tắc nghẽn tại đường ruột, đau bụng",
    "Thủy đậu": "sốt, đau đầu, đau nhức cơ, nốt rạ đỏ tròn nhỏ, mụn nước, bọng nước, ngứa",
    "U tế bào khổng lồ": "đau tại vị trí xương tổn thương, đau tăng dần, giới hạn vận động, tràn dịch khớp, gãy xương bệnh lý",
    "Viêm buồng trứng": "đau hạ vị, rối loạn kinh nguyệt hoặc mất kinh, sốt nhẹ, đau ngực phải và hai bên sườn, rong kinh, dịch tiết âm đạo nhiều, mệt mỏi, sốt cao, co giật, căng trướng đau bụng dưới, chán ăn, giảm cân",
    "Viêm khớp dạng thấp": "đau khớp, sưng khớp, xơ cứng khớp buổi sáng, mệt mỏi, sốt, bỏng ngứa mắt, nổi nhọt ở chân, chán ăn, tê ngứa ran, khó thở, biến dạng khớp, da khớp đỏ nóng",
    "Viêm phổi ở trẻ em": "sốt, ho, sổ mũi, nghẹt mũi, quấy khóc, ho khan, ho có đờm, thở nhanh liên tục, tím tái da và niêm mạc, rút lõm lồng ngực",
    "Viêm quanh khớp vai": "đau vai nghiêm trọng, giảm biên độ vận động vai, cứng vai, đau nhiều vào buổi tối, teo cơ vai, khó khăn hoạt động hàng ngày",
    "Viêm túi mật": "đau thượng vị kèm ói, đau vùng hạ sườn phải, đau quặn lan ra sau lưng hoặc lên vai phải, sốt nhẹ, phản ứng thành bụng, sốt cao, co cứng thành bụng",
    "Viêm tủy xương": "sốt, đau xương tại vị trí nhiễm khuẩn, sưng nóng đỏ vùng xương tổn thương, hạn chế vận động, mệt mỏi",
    "Xuất tinh ngược": "cực khoái nhưng không xuất tinh ra ngoài, không thấy tinh dịch sau giao hợp, nước tiểu lợn cợn màu trắng đục sau quan hệ",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("crawl.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)

session = requests.Session()
session.headers.update(HEADERS)


def fetch(url, retries=3, timeout=(10, 30)):
    """Fetch URL with retry. timeout=(connect, read) to avoid socket-level hangs."""
    global session
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, timeout=timeout)
            if resp.status_code in (429, 403):
                wait = 60
                log.warning("Bi chan (HTTP %d). Cho %ds...", resp.status_code, wait)
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp
        except (requests.RequestException, ConnectionError, OSError) as e:
            wait = 2 ** attempt + random.uniform(0, 2)
            log.warning(
                "Loi request %s (lan %d/%d): %s. Cho %.1fs...",
                url, attempt, retries, e, wait,
            )
            time.sleep(wait)
            # Recreate session on persistent connection failures
            if attempt >= 2:
                session = requests.Session()
                session.headers.update(HEADERS)
                log.info("Da tao lai session moi (attempt %d)", attempt)
    log.error("That bai sau %d lan: %s", retries, url)
    return None


def get_disease_links_from_index(letter):
    links = []
    page = 1
    while True:
        if page == 1:
            url = INDEX_URL.format(letter=letter)
        else:
            url = INDEX_URL.format(letter=letter) + f"page_{page}"
        resp = fetch(url)
        if resp is None:
            break
        soup = BeautifulSoup(resp.text, "lxml")
        found = soup.select('a[href*="/vie/benh/"]')
        page_links = []
        for a in found:
            href = a.get("href", "")
            if "/vie/benh/" in href and href != "/vie/benh/":
                full = urljoin(BASE_URL, href)
                if full not in [l[1] for l in links] and full not in [l[1] for l in page_links]:
                    name = a.get_text(strip=True)
                    name = re.sub(r":\s*Nguyên nhân.*", "", name).strip()
                    page_links.append((name, full))
        if not page_links:
            break
        links.extend(page_links)
        next_page = soup.select_one(f'a[href*="page_{page + 1}"]')
        if next_page is None:
            break
        page += 1
        time.sleep(random.uniform(0.5, 1.5))
    log.info("Chu cai '%s': tim thay %d benh", letter, len(links))
    return links


def strip_urls(text):
    return URL_PATTERN.sub("", text).strip()


def strip_section_header(text):
    return SECTION_HEADER_NOISE.sub("", text).strip()


def _strip_related_articles(el):
    """Remove 'Xem them' sections and Vinmec internal article links
    from a section element BEFORE text/bullet extraction.
    This prevents article titles from leaking into entity lists."""
    if el is None:
        return
    for a in list(el.select('a[href*="/bai-viet/"], a[href*="/tin-tuc/"]')):
        a.decompose()
    for text_node in list(el.find_all(string=re.compile(
            r'Xem thêm|Đọc thêm|Tham khảo thêm', re.IGNORECASE))):
        try:
            parent = text_node.parent
        except AttributeError:
            continue
        if parent and parent != el:
            for sib in list(parent.find_next_siblings()):
                sib.decompose()
            parent.decompose()


def _truncate_description(text, max_len=500):
    """Truncate description at sentence boundary instead of cutting mid-word."""
    if not text or len(text) <= max_len:
        return text
    truncated = text[:max_len]
    last_period = truncated.rfind('.')
    if last_period > max_len // 2:
        return text[:last_period + 1]
    last_space = truncated.rfind(' ')
    if last_space > max_len // 2:
        return text[:last_space]
    return truncated


def clean_text(el):
    if el is None:
        return ""
    for tag in el.select("script, style, nav, footer, header, .breadcrumb"):
        tag.decompose()
    for a_tag in el.select("a[href]"):
        a_tag.replace_with(a_tag.get_text())
    text = el.get_text(separator="\n", strip=True)
    text = strip_urls(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = strip_section_header(text)
    return text.strip()


def extract_bullet_items(el):
    if el is None:
        return []
    items = []
    for li in el.select("li"):
        t = li.get_text(strip=True)
        t = strip_urls(t)
        t = BULLET_PREFIX.sub("", t).strip()
        if t and len(t) > 2:
            items.append(t)
    if not items:
        text = el.get_text(separator="\n", strip=True)
        for line in text.split("\n"):
            line = strip_urls(line).strip()
            line = BULLET_PREFIX.sub("", line).strip()
            if line and len(line) > 2:
                items.append(line)
    return items


def _is_noise(text, disease_name_lower=""):
    text_lower = text.lower().strip()
    if text_lower in HEADING_BLACKLIST:
        return True
    if VINMEC_AD_PATTERN.search(text):
        return True
    if ARTICLE_TITLE_NOISE.match(text):
        return True
    skip_starts = [
        "xem thêm", "tham khảo", "theo ", "ví dụ", "ngoài ra",
        "tuy nhiên", "nếu ", "trong đó", "bao gồm", "bởi vì",
        "do đó", "giai đoạn", "mức độ", "bệnh nhân", "cụ thể",
        "đọc thêm", "chi tiết", "lưu ý", "chú ý", "có thể",
        "hiện nay", "các nhà khoa học", "khi bị", "một số người",
        "trừ khi", "ngừng dùng", "không đúng", "một phần của",
        "ở những", "trên lâm sàng", "ngoại trừ", "đặc biệt là",
        "tùy thuộc", "tùy theo", "cần phải", "điều này",
        "chính vì", "đó là", "vì vậy", "nhìn chung",
        "thông thường", "một cách", "các dấu hiệu khác như",
        "để chẩn đoán", "bác sĩ sẽ", "bác sĩ có thể",
        "sẽ cần", "sẽ được", "nên đi khám", "cần lưu ý",
        "bác sĩ thường", "người bệnh cần", "bệnh nhân cần",
        "người bệnh nên", "bệnh nhân nên", "cần đến",
        "dựa vào", "thông qua", "nhằm mục đích",
        "đối với", "trong trường hợp", "khi mắc", "khi bệnh",
        "một số trường hợp", "hầu hết", "đa số", "phần lớn",
        "trong quá trình", "ví dụ như", "sau khi",
        "một bệnh", "một loại", "một tình trạng", "một trong",
        "một rối loạn", "một hội chứng",
        # Sentence-fragment connectors (purpose/reason/contrast/advice)
        "để ", "vì ", "nên ", "bởi ", "nhưng ", "mà ",
        "thì ", "rồi ", "sẽ ", "dù ", "mặc dù ", "song ",
        # More contextual fragments
        "gặp trong", "gặp ở", "gặp khi", "gặp nhiều",
        "thường ở", "thường xảy ra", "thường do",
        "xảy ra khi", "xảy ra ở", "xảy ra do",
        "nhiều chuyên gia", "các chuyên gia",
    ]
    if any(text_lower.startswith(sw) for sw in skip_starts):
        return True
    if text_lower in GENERIC_NOISE:
        return True
    if DESCRIPTIVE_PATTERNS.search(text):
        return True
    if text_lower in BODY_PARTS_ONLY:
        return True
    if META_TEXT_PATTERNS.search(text):
        return True
    if FRAGMENT_NOISE.match(text):
        return True
    if disease_name_lower and disease_name_lower in text_lower:
        return True
    if len(text) < 3:
        return True
    if re.match(r'^[\d\s\.\-\+]+$', text):
        return True
    if len(text.split()) == 1 and len(text) < 5:
        return True
    if text.rstrip().endswith("?"):
        return True
    if re.search(r'nên biết$|cần biết$|cần chú ý$', text_lower):
        return True
    if 'thường gặp' in text_lower:
        if re.search(r'(các bệnh|tổng quan|biến chứng|thắc mắc|sàng lọc|cấu tạo|sai lầm).*thường gặp', text_lower):
            return True
        if re.search(r'^\d+\s+nhóm\s+', text_lower):
            return True
        if re.search(r'thường gặp\s+(ở\s+(thực quản|phổi|khớp|trẻ)|nhất$)', text_lower):
            return True
        before_tg = re.split(r'thường gặp', text_lower)[0].strip()
        if not before_tg or len(before_tg.split()) <= 2:
            return True
    if re.search(r'có thể (xảy ra|gặp phải|gặp ở|gặp khi|gặp là|xuất hiện ở)', text_lower):
        return True
    if re.search(r'có thể gặp\s*(như)?$', text_lower):
        return True
    if re.search(r'dễ xảy ra ở', text_lower):
        return True
    if re.search(r'(chưa rõ|chưa biết|chưa được (xác định|hiểu rõ)|không rõ ràng|chưa xác định)', text_lower):
        return True
    if re.search(r'^(các )?(biến chứng|triệu chứng|tác dụng phụ).*(có thể gặp|thường gặp)', text_lower):
        return True
    _heading_starts_noise = [
        'triệu chứng ', 'biểu hiện ', 'dấu hiệu ',
        'nguồn gốc ', 'phương pháp điều trị ', 'phương pháp chẩn đoán ',
        'cách điều trị ', 'cách phòng ngừa ', 'cách chẩn đoán ',
        'ý nghĩa ', 'vai trò ', 'tổng quan về ',
    ]
    if any(text_lower.startswith(hs) for hs in _heading_starts_noise):
        return True
    if re.search(r'là gì', text_lower):
        return True
    if re.search(r'\?\s+[A-ZÀ-Ỹ]', text):
        return True
    if re.search(r'(các biện pháp|phương pháp|cách|biện pháp)\s+(sau|như sau|dưới đây|trên)\s*:?\s*$', text_lower):
        return True
    if re.search(r'^để (phòng ngừa|điều trị|chẩn đoán)\s+.{0,50},\s*(có thể|cần|nên)', text_lower):
        return True
    if re.search(r'ý nghĩa.{0,20}(chỉ số|thông số|xét nghiệm)', text_lower):
        return True
    # Detect leftover sentence fragments: short items starting lowercase
    # that are contextual/temporal connectors, not medical terms
    if len(text.split()) <= 3 and text[0:1].islower():
        _fragment_noise = [
            "trong thời gian", "gặp trong", "thường ở", "thường do",
            "thường gặp", "thường khi", "thường là",
            "nhiều hơn", "nhiều năm", "các loại", "các vấn đề",
        ]
        if any(text_lower.startswith(fn) for fn in _fragment_noise):
            return True
    # Backslash in text is a parsing artifact
    if '\\' in text:
        return True
    return False


def _clean_phrase(text):
    text = re.sub(r"^\d+[\.\)]\s*", "", text).strip(":;., ")
    text = LEADING_CONNECTORS.sub("", text).strip()
    text = re.sub(r"\s{2,}", " ", text)
    text = text.strip(":;., ")
    return text.strip()


def _split_long_text(text):
    """Tach van ban dai thanh cac cum tu ngan.
    Buoc 1: Tach tren dau ';' hoac '.'.
    Buoc 2: Neu van > 15 tu, tach tiep tren dau ','.
    Buoc 3: Loai bo phan > 20 tu (giu trong raw_sections cho PhoBERT).
    Giu nguyen viet hoa goc.
    """
    parts = re.split(r"[;]\s*|\.\s+", text)
    results = []
    for p in parts:
        p = p.strip()
        p = re.sub(r"\s{2,}", " ", p)
        if not p or len(p) < 3:
            continue
        if len(p.split()) > 15:
            sub_parts = re.split(r",\s*", p)
            for sp in sub_parts:
                sp = sp.strip()
                if 3 <= len(sp) <= 120 and 1 <= len(sp.split()) <= 20:
                    results.append(sp)
        elif len(p) <= 120:
            results.append(p)
    return results


_EMBEDDED_LIST_SPLIT = re.compile(
    r"(?:kèm theo|kèm|bao gồm|như|gồm|gồm có|bao gồm các triệu chứng|"
    r"các triệu chứng.*?như|biểu hiện.*?như|dấu hiệu.*?như|"
    r"triệu chứng.*?bao gồm|triệu chứng.*?gồm|"
    r"triệu chứng đầu tiên là|triệu chứng.*?là)\s*:?\s*",
    re.IGNORECASE,
)


def _extract_from_paragraph(text, disease_name=""):
    """Extract entity tu doan van (khong phai bullet list).
    Tach cac cum tu sau 'kèm theo', 'như:', 'bao gồm', dau ':' v.v.
    Cung extract cau ngan truc tiep neu khong co connector.
    """
    results = []
    dn_lower = disease_name.lower() if disease_name else ""

    def _add_item(item):
        """Helper: clean & add item neu hop le."""
        item = item.strip().rstrip(".")
        item = re.sub(r"\s{2,}", " ", item)
        if not item or len(item) < 2 or len(item) > 120:
            return
        if ";" in item and len(item) > 40:
            return
        if _is_noise(item, dn_lower):
            return
        if re.match(r"^(sau|trước|trong quá trình|ví dụ)\s*:", item, re.IGNORECASE):
            return
        if item.lower() in {r.lower() for r in results}:
            return
        results.append(item)

    parts = _EMBEDDED_LIST_SPLIT.split(text)
    if len(parts) > 1:
        for part in parts[1:]:
            items = re.split(r",\s*", part)
            for item in items:
                _add_item(item)

    colon_idx = text.find(":")
    if 0 < colon_idx < len(text) - 5:
        after = text[colon_idx + 1:].strip()
        items = re.split(r"[,;]\s*", after)
        for item in items:
            _add_item(item)

    la_match = re.search(
        r"(?:(?<!gọi )(?<!còn )là|gồm có|xuất hiện)\s+(.+)",
        text, re.IGNORECASE,
    )
    if la_match and not results:
        after = la_match.group(1)
        items = re.split(r",\s*", after)
        for item in items:
            _add_item(item)

    if not results:
        p = _clean_phrase(text)
        if p and len(p.split()) > 15:
            p = re.sub(r'\s*\([^)]*\)\s*', ' ', p).strip()
            p = re.sub(r'\s{2,}', ' ', p)
        if p and len(p.split()) <= 15 and not _is_noise(p, dn_lower):
            results.append(p)

    return results


def extract_short_symptoms(bullet_items, disease_name=""):
    short = []
    seen = set()
    dn_lower = disease_name.lower() if disease_name else ""

    for item in bullet_items:
        item = re.sub(r"^\d+[\.\)]\s*", "", item).strip(":;., ")
        if not item:
            continue

        colon_idx = item.find(":")
        if 0 < colon_idx < 80:
            after = item[colon_idx + 1:].strip()
            parts = re.split(r",\s*", after)
            for part in parts:
                part = part.strip().rstrip(".")
                part_lower = part.lower()
                if part and 2 <= len(part) <= 80 and part_lower not in seen and not _is_noise(part, dn_lower):
                    seen.add(part_lower)
                    short.append(part)
            head = _clean_phrase(item[:colon_idx])
            head_lower = head.lower()
            if head and head_lower not in seen and not _is_noise(head, dn_lower):
                seen.add(head_lower)
                short.append(head)
            continue

        p = _clean_phrase(item)
        p_lower = p.lower() if p else ""
        word_count = len(p.split()) if p else 0
        if word_count <= 15:
            if p and p_lower not in seen and not _is_noise(p, dn_lower):
                seen.add(p_lower)
                short.append(p)
        else:
            para_results = _extract_from_paragraph(item, disease_name)
            if para_results:
                for pr in para_results:
                    pr_lower = pr.lower()
                    if pr_lower not in seen and not _is_noise(pr, dn_lower):
                        seen.add(pr_lower)
                        short.append(pr)
            else:
                sub_phrases = _split_long_text(item)
                for sp in sub_phrases:
                    sp_lower = sp.lower()
                    if len(sp.split()) <= 15 and sp_lower not in seen and not _is_noise(sp, dn_lower):
                        seen.add(sp_lower)
                        short.append(sp)
    return short


def extract_short_causes(bullet_items, disease_name=""):
    short = []
    seen = set()
    dn_lower = disease_name.lower() if disease_name else ""

    for item in bullet_items:
        item = re.sub(r"^\d+[\.\)]\s*", "", item).strip(":;., ")
        if not item:
            continue

        colon_idx = item.find(":")
        if 0 < colon_idx < 80:
            head = _clean_phrase(item[:colon_idx])
            head_lower = head.lower()
            if head and head_lower not in seen and not _is_noise(head, dn_lower):
                seen.add(head_lower)
                short.append(head)
            continue

        p = _clean_phrase(item)
        p_lower = p.lower() if p else ""
        word_count = len(p.split()) if p else 0
        if word_count <= 15:
            if p and p_lower not in seen and not _is_noise(p, dn_lower):
                seen.add(p_lower)
                short.append(p)
        else:
            para_results = _extract_from_paragraph(item, disease_name)
            if para_results:
                for pr in para_results:
                    pr_lower = pr.lower()
                    if pr_lower not in seen and not _is_noise(pr, dn_lower):
                        seen.add(pr_lower)
                        short.append(pr)
            else:
                sub_phrases = _split_long_text(item)
                for sp in sub_phrases:
                    sp_lower = sp.lower()
                    if len(sp.split()) <= 15 and sp_lower not in seen and not _is_noise(sp, dn_lower):
                        seen.add(sp_lower)
                        short.append(sp)
    return short


def find_section(soup, keywords):
    detail = soup.select_one("section.detail_sick") or soup
    for h2 in detail.select("h2"):
        h2_text = h2.get_text(strip=True).lower()
        if any(kw in h2_text for kw in keywords):
            body_div = h2.find_next_sibling("div", class_="body")
            if body_div:
                return body_div
            sibling = h2.find_next_sibling()
            if sibling and sibling.name != "h2":
                return sibling
            parent = h2.find_parent("div", class_="item_detial_sick")
            if parent:
                return parent
    return None


def extract_specialty(soup):
    """Trich xuat chu de (topic tags) tu cuoi bai viet.
    Truoc day lay tu nav menu (tat ca chuyen khoa) -> sai.
    Gio lay tu .list_topic_bottom_detail_drug (topic tags cua bai viet)."""
    topics = []
    for a in soup.select('.list_topic_bottom_detail_drug a[href*="/chu-de/"]'):
        name = a.get_text(strip=True)
        if name and name not in topics:
            topics.append(name)
    if not topics:
        content = soup.select_one('section.detail_sick') or soup.select_one('.content_detail_sick')
        if content:
            for a in content.select('a[href*="/chu-de/"]'):
                name = a.get_text(strip=True)
                if name and name not in topics:
                    topics.append(name)
    return topics


def parse_disease_page(url):
    resp = fetch(url)
    if resp is None:
        return None

    soup = BeautifulSoup(resp.text, "lxml")

    title_el = (
        soup.select_one("div.f30.bold")
        or soup.select_one("h1")
        or soup.select_one("title")
    )
    disease_name = title_el.get_text(strip=True) if title_el else ""
    disease_name = re.sub(r":\s*Nguyên nhân.*", "", disease_name).strip()
    disease_name = re.sub(r"\s*\|\s*Vinmec$", "", disease_name).strip()

    symptoms_el = find_section(soup, ["triệu chứng", "trieu chung"])
    prevention_el = find_section(soup, ["phòng ngừa", "phong ngua"])
    diagnosis_el = find_section(soup, ["chẩn đoán", "chan doan"])

    for _el in [symptoms_el, prevention_el, diagnosis_el]:
        _strip_related_articles(_el)

    symptoms_text = clean_text(symptoms_el)
    prevention_text = clean_text(prevention_el)
    diagnosis_text = clean_text(diagnosis_el)

    symptoms_bullets = extract_bullet_items(symptoms_el)
    symptoms_short = extract_short_symptoms(symptoms_bullets, disease_name)

    specialties = extract_specialty(soup)

    return {
        "disease_name": disease_name,
        "symptoms_text": symptoms_text,
        "symptoms_short": symptoms_short,
        "prevention": prevention_text,
        "diagnosis": diagnosis_text,
        "specialties": specialties,
    }


def build_json_entry(data):
    return {
        "disease": data["disease_name"],
        "specialties": data.get("specialties", []),
        "symptoms": data["symptoms_short"],
        "diagnosis": data.get("diagnosis", ""),
        "prevention": data.get("prevention", ""),
        "_symptoms_text": data.get("symptoms_text", ""),
    }


def clean_entity_list(entities):
    """Lam sach danh sach entity: strip connector, loai noise, loai trung lap,
    loai body-part dung mot minh, loai meta-text. Giu nguyen case goc.
    Tach entity co chua ';' thanh nhieu items."""
    cleaned = []
    seen = set()

    def _fix_parens(text):
        """Fix ngoac don khong can bang (bao gom dau '…)').
        Loop cho den khi can bang hoac het thay doi.
        """
        text = re.sub(r'…\)', '', text).strip()
        for _ in range(3):
            opens = text.count("(")
            closes = text.count(")")
            if opens == closes:
                break
            if closes > opens:
                idx = text.index(")")
                text = text[:idx] + text[idx + 1:]
            elif opens > closes:
                idx = text.index("(")
                after_paren = text[idx + 1:]
                if len(after_paren) < 30:
                    text = text[:idx].strip()
                else:
                    text = text[:idx] + after_paren
            text = re.sub(r"\s{2,}", " ", text).strip()
        return text

    def _split_long_entity(item):
        """Tach entity dai (>100 chars) thanh cac cum ngan.
        Tach tren dau '. ' (khi sau co viet hoa) hoac '; '.
        Tra ve list cac phan."""
        if len(item) <= 100:
            return [item]
        parts = re.split(r'(?<=[.;])\s+(?=[A-ZÀ-Ỹ])', item)
        if len(parts) > 1:
            return [p.strip() for p in parts if p.strip()]
        parts = re.split(r'\.\s+', item)
        if len(parts) > 1:
            return [p.strip().rstrip('.') for p in parts if p.strip()]
        if len(item) > 120:
            truncated = item[:120]
            last_space = truncated.rfind(' ')
            if last_space > 60:
                truncated = truncated[:last_space]
            return [truncated]
        return [item]

    def _try_add(item):
        if not item or not isinstance(item, str):
            return
        item = item.strip()
        item = URL_PATTERN.sub("", item).strip()
        item = BULLET_PREFIX.sub("", item).strip()
        item = _fix_parens(item)
        item = _clean_phrase(item)
        if not item or _is_noise(item):
            return
        item_lower = item.lower()
        if item_lower not in seen:
            seen.add(item_lower)
            cleaned.append(item)

    for item in entities:
        if not item or not isinstance(item, str):
            continue
        if ";" in item:
            parts = item.split(";")
            all_balanced = all(p.count("(") == p.count(")") for p in parts)
            if all_balanced:
                for sub in parts:
                    _try_add(sub.strip())
            else:
                _try_add(item)
        else:
            _try_add(item)

    final = []
    seen2 = set()
    for item in cleaned:
        if len(item) > 100:
            parts = _split_long_entity(item)
            for p in parts:
                p = _clean_phrase(p)
                if p and not _is_noise(p) and len(p.split()) <= 20 and p.lower() not in seen2:
                    seen2.add(p.lower())
                    final.append(p)
        else:
            if len(item.split()) <= 20 and item.lower() not in seen2:
                seen2.add(item.lower())
                final.append(item)
    return final


def clean_raw_text(text):
    """Lam sach van ban raw section: loai URL, link thua, khoang trang,
    va cac doan bai viet lien quan cuoi trang."""
    if not text or not isinstance(text, str):
        return ""
    text = URL_PATTERN.sub("", text)
    xem_them_match = re.search(
        r'\n\s*(Xem thêm|Đọc thêm|Tham khảo thêm)\s*:?\s*\n',
        text, re.IGNORECASE,
    )
    if xem_them_match:
        text = text[:xem_them_match.start()].strip()
    text = re.sub(
        r"^(Xem thêm|\u0110ọc thêm|Tham khảo|Link nguồn|Nguồn)[:\s].*$",
        "", text, flags=re.MULTILINE | re.IGNORECASE
    )
    text = re.sub(
        r"\n\n(?:[^\n]{5,80}\?\s*\n?)+\s*$",
        "", text, flags=re.MULTILINE
    )
    for _ in range(5):
        new_text = re.sub(r"\n([^\n]{5,80})\s*$", lambda m: "" if not m.group(1).rstrip().endswith((".",":",";")) else m.group(0), text)
        if new_text == text:
            break
        text = new_text
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


# ── Specialty normalization ──────────────────────────────────────────

# Whitelist of valid medical specialties / broad categories
# (only these are kept; everything else – disease names, symptoms, random tags – is dropped)
VALID_SPECIALTIES = {
    # Core clinical departments
    "Tiêu hóa", "Nhi", "Tim mạch", "Ung thư", "Truyền nhiễm",
    "Cơ Xương Khớp", "Hô hấp", "Thần kinh", "Phụ khoa", "Mắt",
    "Tiết niệu", "Nam khoa", "Da liễu", "Tai mũi họng", "Tâm thần",
    "Nội tiết", "Răng hàm mặt", "Ung bướu", "Gan mật tụy", "Dị ứng",
    "Dinh dưỡng", "Tâm lý", "Di truyền",
    # Mother & child
    "Mang thai", "Sinh con", "Thai sản", "Sơ sinh", "Trẻ sơ sinh",
    "Vô sinh", "Hỗ trợ sinh sản", "Cấp cứu sản khoa", "Sàng lọc trước sinh",
    # Treatment modalities
    "Xạ trị", "Hóa trị", "Vacxin", "Tiêm chủng", "Can thiệp tim mạch",
    "Phẫu thuật nội soi", "Phẫu thuật robot", "Nội soi", "Nội soi tiêu hóa",
    "Lọc máu", "Vật lý trị liệu", "Phục hồi chức năng",
    "Liệu pháp miễn dịch tự thân", "Sinh thiết",
    # Body systems / organs (useful for chatbot routing)
    "Não", "Máu", "Phổi", "Thận", "Gan", "Da", "Cột sống",
    "Tuyến giáp", "Hệ miễn dịch", "Bàng quang", "Thực quản", "Dạ dày",
    "Võng mạc", "Giác mạc", "Tinh hoàn", "Âm đạo", "Buồng trứng",
    "Van tim", "Động mạch", "Tĩnh mạch", "Tủy sống", "Đĩa đệm",
    "Dây thần kinh", "Hồng cầu", "Tử cung", "Hậu môn", "Túi mật",
    "Ruột non", "Tuyến yên", "Động mạch chủ", "Nước ối",
    # Key disease categories (useful for chatbot)
    "HIV", "Bệnh lao", "Bệnh lây qua đường tình dục",
    "Trầm cảm", "Đột quỵ", "Tăng huyết áp", "Huyết áp",
    "Tiểu đường", "Suy thận", "Suy tim", "Suy giáp",
    "Rối loạn kinh nguyệt", "Kinh nguyệt", "Mãn kinh",
    "Virus HPV", "Quan hệ tình dục", "Rối loạn giấc ngủ",
    "Huyết khối tĩnh mạch sâu", "Viêm khớp", "Thiếu máu",
    "Viêm đường tiết niệu", "Viêm phổi", "Vàng da",
    "Trào ngược dạ dày thực quản", "Rối loạn di truyền",
    "Đột biến gen", "Nhiễm sắc thể", "Tiêu chảy", "Táo bón",
    "Cận thị", "Loạn thị", "Tật khúc xạ",
    "Nội tiết tố", "Hormone", "Protein", "Vitamin D",
    "Mất ngủ", "Tự kỷ", "Sinh non",
    "Xét nghiệm nước tiểu", "Nước tiểu", "Protein niệu",
    "Miễn dịch", "Ký sinh trùng", "Nhiễm trùng",
    "Thanh quản", "Sinh non", "Dị tật thai nhi",
    "Sốt", "Đau bụng", "Hút thuốc lá", "Trĩ",
    "Siêu âm tim", "Chuyển dạ", "Thị lực",
}

_SPECIALTY_NORMALIZE_MAP = {
    "Bệnh truyền nhiễm": "Truyền nhiễm",
    "Bệnh van tim": "Van tim",
    "Bệnh trĩ": "Trĩ",
    "bệnh mạch vành": "Mạch vành",
    "Bệnh lỵ": "Lỵ",
    "bệnh thấp tim": "Thấp tim",
    "bệnh thấp tim ở trẻ em": "Thấp tim",
    "bệnh tim bẩm sinh": "Tim bẩm sinh",
    "Bệnh tế bào thần kinh vận động": "Tế bào thần kinh vận động",
    "Điều trị bệnh mạch vành": "Mạch vành",
    "Nguyên nhân bệnh mạch vành": "Mạch vành",
    "Triệu chứng bệnh mạch vành": "Mạch vành",
    "Triệu chứng bênh thương hàn": "Thương hàn",
    "Bệnh thương hàn": "Thương hàn",
    "Bệnh tự kỷ ở người lớn": "Tự kỷ",
    "Điều trị tự kỷ ở người lớn": "Tự kỷ",
    "Triệu chứng tự kỷ ở người lớn": "Tự kỷ",
    "Pap smearUng thư": "Pap smear",
    "Virus HPV.": "Virus HPV",
    "Hội chứng Sjogren (Khô mắt": "Hội chứng Sjogren",
    "miệng)": None,  # remove garbage fragment
    "Suy giảm hệ thống miễn dịcH": "Suy giảm miễn dịch",
    "Hẹp thực quản có nguy hiểm không": "Hẹp thực quản",
    "Nguyên nhân của bệnh hẹp thực quản": "Hẹp thực quản",
    "Triệu chứng của bệnh hẹp thực quản": "Hẹp thực quản",
    "hở van 2 lá": "Hở van 2 lá",
    "Tác hại của ngủ ngáy": "Ngủ ngáy",
}


def _normalize_specialties(specialties):
    """Normalize specialty names: NFC unicode, fix known variants,
    filter to VALID_SPECIALTIES whitelist, dedup."""
    if not specialties:
        return specialties
    seen = set()
    result = []
    for s in specialties:
        s = unicodedata.normalize("NFC", s).strip()
        # Apply known normalizations
        if s in _SPECIALTY_NORMALIZE_MAP:
            s = _SPECIALTY_NORMALIZE_MAP[s]
            if s is None:
                continue  # skip garbage entries
        # Capitalize first letter
        if s and s[0].islower():
            s = s[0].upper() + s[1:]
        # Only keep specialties in the whitelist
        if s not in VALID_SPECIALTIES:
            continue
        s_lower = s.lower()
        if s_lower not in seen:
            seen.add(s_lower)
            result.append(s)
    return result


def clean_disease_entry(entry):
    """Lam sach mot entry benh trong JSON (chi giu 5 truong)."""
    symptoms = entry.get("symptoms", [])
    if not symptoms:
        symptoms = entry.get("entities", {}).get("symptoms", [])

    diagnosis = entry.get("diagnosis", "")
    if not diagnosis:
        diagnosis = entry.get("raw_sections", {}).get("diagnosis", "")

    prevention = entry.get("prevention", "")
    if not prevention:
        prevention = entry.get("raw_sections", {}).get("prevention", "")

    specialties = entry.get("specialties", [])
    if len(specialties) > 10:
        specialties = []
    specialties = _normalize_specialties(specialties)

    cleaned = {
        "disease": entry.get("disease", "").strip(),
        "specialties": specialties,
        "symptoms": clean_entity_list(symptoms),
        "diagnosis": clean_raw_text(diagnosis),
        "prevention": clean_raw_text(prevention),
        "_symptoms_text": clean_raw_text(entry.get("_symptoms_text", "")),
    }
    return cleaned


def generate_cleaning_report(original_data, cleaned_data):
    """Tao bao cao thong ke truoc/sau khi lam sach."""
    lines = []
    lines.append("=" * 60)
    lines.append("BAO CAO LAM SACH DU LIEU Y TE")
    lines.append("=" * 60)
    lines.append(f"Tong so benh: {len(cleaned_data)}")
    lines.append("")

    total_sym_orig = 0
    total_sym_clean = 0
    no_symptoms = []
    no_diagnosis = 0
    no_prevention = 0

    for orig, clean in zip(original_data, cleaned_data):
        orig_sym = orig.get("symptoms", orig.get("entities", {}).get("symptoms", []))
        total_sym_orig += len(orig_sym)
        total_sym_clean += len(clean["symptoms"])
        if not clean["symptoms"]:
            no_symptoms.append(clean["disease"])
        if not clean["diagnosis"]:
            no_diagnosis += 1
        if not clean["prevention"]:
            no_prevention += 1

    lines.append("--- THONG KE ---")
    rm = total_sym_orig - total_sym_clean
    pct = (rm / total_sym_orig * 100) if total_sym_orig > 0 else 0
    lines.append(f"  symptoms: {total_sym_orig} goc -> {total_sym_clean} sach (loai {rm} = {pct:.1f}%)")
    lines.append(f"  Benh thieu diagnosis: {no_diagnosis}")
    lines.append(f"  Benh thieu prevention: {no_prevention}")

    lines.append("")
    lines.append(f"--- BENH KHONG CO TRIEU CHUNG: {len(no_symptoms)} ---")
    for d in no_symptoms[:20]:
        lines.append(f"  - {d}")
    if len(no_symptoms) > 20:
        lines.append(f"  ... va {len(no_symptoms) - 20} benh khac")

    lines.append("")
    lines.append("=" * 60)
    return "\n".join(lines)


def save_clean_csv(data, path):
    """Luu du lieu da lam sach ra CSV (UTF-8 BOM)."""
    fieldnames = [
        "disease", "specialties", "symptoms", "diagnosis", "prevention",
    ]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for entry in data:
            writer.writerow({
                "disease": entry["disease"],
                "specialties": ", ".join(entry.get("specialties", [])),
                "symptoms": ", ".join(entry.get("symptoms", [])),
                "diagnosis": entry.get("diagnosis", ""),
                "prevention": entry.get("prevention", ""),
            })
    log.info("Da luu CSV sach: %s (%d dong)", path, len(data))


def _merge_entity_lists(list1, list2):
    """Gop 2 list entity (JSON), loai trung."""
    seen = set()
    merged = []
    for item in (list1 or []) + (list2 or []):
        lower = item.strip().lower()
        if lower not in seen:
            seen.add(lower)
            merged.append(item.strip())
    return merged


def _keep_longer(text1, text2):
    """Giu lai text dai hon."""
    len1 = len(text1) if text1 else 0
    len2 = len(text2) if text2 else 0
    return text1 if len1 >= len2 else text2


def _merge_specialty_lists(spec1, spec2):
    """Gop 2 list specialties (JSON)."""
    seen = set()
    merged = []
    for s in (spec1 or []) + (spec2 or []):
        if s not in seen:
            seen.add(s)
            merged.append(s)
    return merged


def merge_duplicates(entries):
    """Gop cac benh trung lap: merge entities, giu raw section dai hon."""
    name_map = {}
    for e in entries:
        name_map.setdefault(e["disease"], []).append(e)

    merged = []
    merged_names = []
    for name, recs in name_map.items():
        if len(recs) == 1:
            merged.append(recs[0])
            continue

        r1, r2 = recs[0], recs[1]

        merged_rec = {
            "disease": name,
            "specialties": _merge_specialty_lists(
                r1.get("specialties", []), r2.get("specialties", []),
            ),
            "symptoms": _merge_entity_lists(
                r1.get("symptoms", []), r2.get("symptoms", []),
            ),
            "diagnosis": _keep_longer(r1.get("diagnosis", ""), r2.get("diagnosis", "")),
            "prevention": _keep_longer(r1.get("prevention", ""), r2.get("prevention", "")),
            "_symptoms_text": _keep_longer(r1.get("_symptoms_text", ""), r2.get("_symptoms_text", "")),
        }

        merged.append(merged_rec)
        merged_names.append(name)
        log.info("Merged duplicate: %s (2 -> 1)", name)

    return merged, merged_names


def fill_missing_symptoms(entries):
    """Bo sung trieu chung cho benh thieu tu MANUAL_SYMPTOMS."""
    filled = []
    for e in entries:
        name = e["disease"]
        symptoms = e.get("symptoms", [])
        if not symptoms and name in MANUAL_SYMPTOMS:
            sym_list = [s.strip() for s in MANUAL_SYMPTOMS[name].split(",") if s.strip()]
            e["symptoms"] = sym_list
            filled.append(name)
            log.info("Filled symptoms: %s (%d items)", name, len(sym_list))
    return filled


def re_extract_symptoms_from_raw(entries):
    """Re-extract symptoms tu _symptoms_text cho cac benh co symptoms rong."""
    re_extracted = []
    for e in entries:
        disease = e.get("disease", "")
        symptoms = e.get("symptoms", [])
        raw_symptoms = e.get("_symptoms_text", "")

        if not symptoms and raw_symptoms:
            extracted = []
            seen = set()
            for line in raw_symptoms.split("\n"):
                line = line.strip()
                if not line or len(line) < 5:
                    continue
                items = _extract_from_paragraph(line, disease)
                if not items and len(line.split()) > 10:
                    items = _split_long_text(line)
                for item in items:
                    item = _clean_phrase(item)
                    if not item or _is_noise(item, disease.lower()):
                        continue
                    item_lower = item.lower()
                    if item_lower not in seen:
                        seen.add(item_lower)
                        extracted.append(item)
            if extracted:
                e["symptoms"] = clean_entity_list(extracted)
                re_extracted.append(f"{disease} (symptoms: {len(e['symptoms'])})")
                log.info("Re-extracted symptoms: %s -> %d items", disease, len(e["symptoms"]))

    return re_extracted


def run_cleaning(json_entries, output_dir):
    """Lam sach du lieu va ghi file (chi 5 truong: disease, specialties, symptoms, diagnosis, prevention).

    Pipeline:
      1. Lam sach symptoms + raw text diagnosis/prevention
      2. Re-extract symptoms tu _symptoms_text cho benh co symptoms rong
      3. Gop benh trung lap
      4. Bo sung trieu chung cho benh thieu tu MANUAL_SYMPTOMS
      5. Ghi file JSON, CSV va bao cao
    """
    if isinstance(json_entries, str):
        log.info("Doc du lieu tu: %s", json_entries)
        with open(json_entries, "r", encoding="utf-8") as f:
            original_data = json.load(f)
    else:
        original_data = json_entries
    log.info("Lam sach %d benh...", len(original_data))

    cleaned_data = [clean_disease_entry(e) for e in original_data]

    re_extracted_names = re_extract_symptoms_from_raw(cleaned_data)
    if re_extracted_names:
        log.info("Da re-extract symptoms cho %d benh", len(re_extracted_names))

    cleaned_data, merged_names = merge_duplicates(cleaned_data)
    if merged_names:
        log.info("Da gop %d cap benh trung: %s", len(merged_names), merged_names)

    filled_names = fill_missing_symptoms(cleaned_data)
    if filled_names:
        log.info("Da bo sung trieu chung cho %d benh", len(filled_names))

    cleaned_data.sort(key=lambda x: x["disease"])

    for e in cleaned_data:
        e.pop("_symptoms_text", None)

    report = generate_cleaning_report(original_data, cleaned_data)
    extra_lines = []
    extra_lines.append("")
    extra_lines.append("--- MERGE BENH TRUNG ---")
    if merged_names:
        for n in merged_names:
            extra_lines.append(f"  Merged: {n}")
    else:
        extra_lines.append("  Khong co benh trung lap.")
    extra_lines.append(f"  Ket qua: {len(original_data)} -> {len(cleaned_data)} benh")
    extra_lines.append("")
    extra_lines.append("--- RE-EXTRACT SYMPTOMS ---")
    if re_extracted_names:
        for n in re_extracted_names:
            extra_lines.append(f"  Re-extracted: {n}")
    else:
        extra_lines.append("  Khong can re-extract.")
    extra_lines.append(f"  Tong: {len(re_extracted_names)} benh duoc re-extract")
    extra_lines.append("")
    extra_lines.append("--- BO SUNG TRIEU CHUNG ---")
    if filled_names:
        for n in filled_names:
            extra_lines.append(f"  Filled: {n}")
    else:
        extra_lines.append("  Tat ca benh da co trieu chung.")
    extra_lines.append(f"  Tong: {len(filled_names)} benh duoc bo sung")
    extra_lines.append("")

    extra_lines.append("--- THONG KE SAU XU LY ---")
    extra_lines.append(f"  Tong so benh: {len(cleaned_data)}")
    no_sym = sum(1 for e in cleaned_data if not e.get("symptoms"))
    no_diag = sum(1 for e in cleaned_data if not e.get("diagnosis"))
    no_prev = sum(1 for e in cleaned_data if not e.get("prevention"))
    dupes = [n for n in set(e["disease"] for e in cleaned_data)
             if sum(1 for e2 in cleaned_data if e2["disease"] == n) > 1]
    extra_lines.append(f"  Benh thieu trieu chung: {no_sym}")
    extra_lines.append(f"  Benh thieu chan doan: {no_diag}")
    extra_lines.append(f"  Benh thieu phong ngua: {no_prev}")
    extra_lines.append(f"  Benh trung lap con lai: {len(dupes)}")
    extra_lines.append("")
    extra_lines.append("=" * 60)
    report += "\n" + "\n".join(extra_lines)
    try:
        print(report)
    except UnicodeEncodeError:
        import sys
        sys.stdout.buffer.write(report.encode("utf-8", errors="replace"))
        sys.stdout.buffer.write(b"\n")

    os.makedirs(output_dir, exist_ok=True)
    json_path = os.path.join(output_dir, "vinmec_data.json")
    csv_path = os.path.join(output_dir, "vinmec_data.csv")
    report_path = os.path.join(output_dir, "vinmec_cleaning_report.txt")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(cleaned_data, f, ensure_ascii=False, indent=2)
    log.info("Da luu JSON: %s (%d entries)", json_path, len(cleaned_data))

    save_clean_csv(cleaned_data, csv_path)

    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report)
    log.info("Da luu bao cao: %s", report_path)
    return cleaned_data


def save_checkpoint(json_entries, output_dir):
    cp = os.path.join(output_dir, ".checkpoint.json")
    with open(cp, "w", encoding="utf-8") as f:
        json.dump(json_entries, f, ensure_ascii=False)


def load_checkpoint(output_dir):
    cp = os.path.join(output_dir, ".checkpoint.json")
    if os.path.exists(cp):
        with open(cp, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def crawl_single(args):
    name, url, delay_min, delay_max = args
    time.sleep(random.uniform(delay_min, delay_max))
    log.info("Dang crawl: %s", name or url)
    data = parse_disease_page(url)
    if data is None:
        log.warning("Khong lay duoc du lieu: %s", url)
    return data


def main():
    parser = argparse.ArgumentParser(description="Crawl & lam sach du lieu benh tu Vinmec")
    parser.add_argument("--workers", type=int, default=5, help="So luong dong (mac dinh: 5)")
    parser.add_argument("--delay", type=float, default=1.0, help="Delay toi thieu giua cac request (giay)")
    parser.add_argument("--output", type=str, default="output", help="Thu muc xuat file")
    parser.add_argument("--letters", type=str, default=LETTERS, help="Cac chu cai can crawl (vi du: abc)")
    parser.add_argument("--resume", action="store_true", help="Tiep tuc tu checkpoint")
    parser.add_argument("--clean-only", action="store_true",
                        help="Chi lam sach du lieu da crawl (khong crawl lai)")
    args = parser.parse_args()

    os.makedirs(args.output, exist_ok=True)

    if args.clean_only:
        json_path = os.path.join(args.output, "vinmec_data.json")
        if not os.path.exists(json_path):
            log.error("Khong tim thay file: %s. Hay crawl truoc.", json_path)
            return
        run_cleaning(json_path, args.output)
        return

    json_entries = []
    crawled_urls = set()

    if args.resume:
        json_entries = load_checkpoint(args.output)
        crawled_urls = {e["url"] for e in json_entries}
        log.info("Tiep tuc tu checkpoint: da co %d benh", len(json_entries))

    log.info("=== BAT DAU CRAWL ===")
    log.info("Chu cai: %s | Workers: %d | Delay: %.1fs+", args.letters, args.workers, args.delay)

    all_links = []
    for letter in args.letters.lower():
        if letter not in LETTERS:
            continue
        links = get_disease_links_from_index(letter)
        for name, url in links:
            if url not in crawled_urls:
                all_links.append((name, url))
        time.sleep(random.uniform(1, 2))

    log.info("Tong so benh can crawl: %d", len(all_links))

    if not all_links:
        log.info("Khong co benh moi can crawl.")
        return

    delay_max = args.delay + 2.0
    tasks = [(name, url, args.delay, delay_max) for name, url in all_links]

    count = 0
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(crawl_single, task): task for task in tasks}
        for future in as_completed(futures):
            data = future.result()
            if data is not None and data["disease_name"]:
                json_entries.append(build_json_entry(data))
                count += 1
                log.info(
                    "OK [%d/%d]: %s (symptoms=%d)",
                    count,
                    len(all_links),
                    data["disease_name"],
                    len(data["symptoms_short"]),
                )

                if count % 50 == 0:
                    save_checkpoint(json_entries, args.output)
                    log.info("Da luu checkpoint tai benh thu %d", count)

    cp = os.path.join(args.output, ".checkpoint.json")
    if os.path.exists(cp):
        os.remove(cp)

    log.info("=== HOAN THANH CRAWL: %d benh ===", len(json_entries))

    log.info("=== LAM SACH DU LIEU ===")
    run_cleaning(json_entries, args.output)
    log.info("=== HOAN THANH ===")


if __name__ == "__main__":
    main()
