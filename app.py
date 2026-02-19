import csv
import html as html_lib
import io
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
try:
    from google_play_scraper import leaderboard
    _GP_MODE = "leaderboard"
except ImportError:
    try:
        from google_play_scraper import list as gp_list
        _GP_MODE = "list"
    except ImportError:
        from google_play_scraper import search as gp_search
        _GP_MODE = "search"
from google_play_scraper import app as gp_app


STOP_WORDS = {
    "the",
    "and",
    "with",
    "for",
    "app",
    "pro",
    "new",
    "free",
    "to",
    "of",
    "in",
    "on",
    "by",
    "a",
    "an",
    "at",
    "from",
    "your",
    "you",
    "my",
    "our",
    "all",
    "any",
    "share",
}

STOP_WORDS_EXTRA = {
    # English pronouns/particles/common filler
    "i",
    "me",
    "we",
    "us",
    "he",
    "she",
    "it",
    "they",
    "them",
    "this",
    "that",
    "these",
    "those",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "do",
    "does",
    "did",
    "have",
    "has",
    "had",
    "will",
    "would",
    "should",
    "could",
    "can",
    "may",
    "might",
    "must",
    "if",
    "or",
    "not",
    "no",
    "yes",
    "just",
    "very",
    "more",
    "most",
    "also",
    "get",
    "use",
    "using",
    # Russian pronouns/particles/common filler
    "и",
    "в",
    "во",
    "на",
    "с",
    "со",
    "к",
    "ко",
    "от",
    "до",
    "по",
    "за",
    "для",
    "из",
    "у",
    "о",
    "об",
    "а",
    "но",
    "или",
    "ли",
    "же",
    "бы",
    "не",
    "ни",
    "да",
    "что",
    "это",
    "как",
    "так",
    "тут",
    "там",
    "где",
    "когда",
    "кто",
    "чей",
    "мой",
    "твой",
    "свой",
    "его",
    "ее",
    "её",
    "их",
    "мы",
    "вы",
    "они",
    "она",
    "оно",
    "он",
    "мне",
    "тебе",
    "нам",
    "вам",
    "них",
    "них",
    "этот",
    "эта",
    "эти",
    "тот",
    "та",
    "те",
    "уже",
    "ещё",
    "еще",
    # English prepositions/conjunctions/question words/particles
    "about",
    "above",
    "across",
    "after",
    "against",
    "along",
    "among",
    "around",
    "as",
    "before",
    "behind",
    "below",
    "beneath",
    "beside",
    "between",
    "beyond",
    "but",
    "because",
    "while",
    "though",
    "although",
    "until",
    "through",
    "throughout",
    "under",
    "over",
    "upon",
    "within",
    "without",
    "into",
    "onto",
    "off",
    "out",
    "than",
    "then",
    "when",
    "where",
    "which",
    "what",
    "who",
    "whom",
    "whose",
    "why",
    "how",
    "ever",
    "each",
    "either",
    "neither",
    "both",
    "such",
    # Russian prepositions/conjunctions/question words/particles
    "без",
    "при",
    "про",
    "под",
    "над",
    "между",
    "через",
    "чтобы",
    "чтоб",
    "потому",
    "поэтому",
    "который",
    "которая",
    "которые",
    "какой",
    "какая",
    "какие",
    "зачем",
    "почему",
    "куда",
    "откуда",
    "разве",
    "ведь",
    "пусть",
    "либо",
    "ибо",
    "their",
    "there",
    "here",
    "its",
    "our",
    "ours",
    "your",
    "yours",
    "his",
    "her",
    "hers",
    "their",
    "theirs",
    "ourselves",
    "yourself",
    "yourselves",
    "himself",
    "herself",
    "themselves",
    "каких",
    "каком",
    "какую",
    "какому",
    "котором",
    "которую",
    "которых",
    "которого",
    "которому",
    "этого",
    "этому",
    "этим",
    "этом",
    "этой",
}

# Heuristic adjective filtering to reduce non-keyword noise.
ADJECTIVE_SUFFIXES_EN = ("ive", "ous", "ful", "less", "able", "ible", "al", "ic")
ADJECTIVE_SUFFIXES_RU = (
    "ый",
    "ий",
    "ой",
    "ая",
    "яя",
    "ое",
    "ее",
    "ые",
    "ие",
    "ого",
    "его",
    "ому",
    "ему",
    "ым",
    "им",
    "ую",
    "юю",
)

NOISE_KEYWORDS = {
    "http",
    "https",
    "www",
    "com",
    "org",
    "net",
    "io",
    "co",
    "ru",
    "appstore",
    "playstore",
    "googleplay",
    "utm",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "cookie",
    "cookies",
    "policy",
    "privacy",
    "terms",
    "conditions",
    "android",
    "ios",
    "iphone",
    "ipad",
    "version",
    "update",
    "updates",
    "download",
    "install",
    "installed",
    "tap",
    "click",
    "website",
    "site",
    "email",
    "support",
    "official",
    "all",
    "any",
    "share",
    "shares",
    "shared",
    "every",
    "everything",
    "something",
    "anything",
    "everyone",
    "anyone",
}

NON_LATIN_LANG_BASES = {"ru", "uk", "ar", "he", "ja", "ko", "zh", "th", "el", "hi"}

HISTORY_PATH = Path("aso_history.csv")

REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (ASO Keyword Spy Tool)",
    "Accept": "application/json",
}

APP_STORE_LOCALES = {
    "En (USA)": {"country": "us", "lang": "en"},
    "En (Australia)": {"country": "au", "lang": "en"},
    "En (UK)": {"country": "gb", "lang": "en"},
    "En (Canada)": {"country": "ca", "lang": "en"},
    "Ar": {"country": "sa", "lang": "ar"},
    "Hungarian": {"country": "hu", "lang": "hu"},
    "Vietnam": {"country": "vn", "lang": "vi"},
    "Greek": {"country": "gr", "lang": "el"},
    "Danish": {"country": "dk", "lang": "da"},
    "Hebrew": {"country": "il", "lang": "he"},
    "Indonesian": {"country": "id", "lang": "id"},
    "Spanish (Spain)": {"country": "es", "lang": "es"},
    "Spanish (Mexico)": {"country": "mx", "lang": "es-MX"},
    "Italian": {"country": "it", "lang": "it"},
    "Catalan": {"country": "es", "lang": "ca"},
    "Chinese (Trad)": {"country": "tw", "lang": "zh-TW"},
    "Chinese (Simpl)": {"country": "cn", "lang": "zh-CN"},
    "Korean": {"country": "kr", "lang": "ko"},
    "Malay": {"country": "my", "lang": "ms"},
    "German": {"country": "de", "lang": "de"},
    "Dutch": {"country": "nl", "lang": "nl"},
    "Norwegian": {"country": "no", "lang": "no"},
    "Polish": {"country": "pl", "lang": "pl"},
    "Portugues (Brasil)": {"country": "br", "lang": "pt-BR"},
    "Portuguese (Portugal)": {"country": "pt", "lang": "pt-PT"},
    "Romanian": {"country": "ro", "lang": "ro"},
    "Russian": {"country": "ru", "lang": "ru"},
    "Slovak": {"country": "sk", "lang": "sk"},
    "Thai": {"country": "th", "lang": "th"},
    "Turkish": {"country": "tr", "lang": "tr"},
    "Ukrainian": {"country": "ua", "lang": "uk"},
    "Finnish": {"country": "fi", "lang": "fi"},
    "French": {"country": "fr", "lang": "fr"},
    "French (Canada)": {"country": "ca", "lang": "fr-CA"},
    "Hindi": {"country": "in", "lang": "hi"},
    "Croatian": {"country": "hr", "lang": "hr"},
    "Czech": {"country": "cz", "lang": "cs"},
    "Swedish": {"country": "se", "lang": "sv"},
    "Japanese": {"country": "jp", "lang": "ja"},
}

GOOGLE_PLAY_LOCALES = {
    "English (US)": {"country": "us", "lang": "en"},
    "English (Australia)": {"country": "au", "lang": "en"},
    "English (UK)": {"country": "gb", "lang": "en"},
    "English (Canada)": {"country": "ca", "lang": "en"},
    "Arabic": {"country": "sa", "lang": "ar"},
    "Hungarian": {"country": "hu", "lang": "hu"},
    "Vietnamese": {"country": "vn", "lang": "vi"},
    "Greek": {"country": "gr", "lang": "el"},
    "Danish": {"country": "dk", "lang": "da"},
    "Hebrew": {"country": "il", "lang": "he"},
    "Indonesian": {"country": "id", "lang": "id"},
    "Spanish (Spain)": {"country": "es", "lang": "es"},
    "Spanish (Mexico)": {"country": "mx", "lang": "es-419"},
    "Italian": {"country": "it", "lang": "it"},
    "Catalan": {"country": "es", "lang": "ca"},
    "Chinese (Traditional)": {"country": "tw", "lang": "zh-TW"},
    "Chinese (Simplified)": {"country": "cn", "lang": "zh-CN"},
    "Korean": {"country": "kr", "lang": "ko"},
    "Malay": {"country": "my", "lang": "ms"},
    "German": {"country": "de", "lang": "de"},
    "Dutch": {"country": "nl", "lang": "nl"},
    "Norwegian": {"country": "no", "lang": "no"},
    "Polish": {"country": "pl", "lang": "pl"},
    "Portuguese (Brazil)": {"country": "br", "lang": "pt-BR"},
    "Portuguese (Portugal)": {"country": "pt", "lang": "pt-PT"},
    "Romanian": {"country": "ro", "lang": "ro"},
    "Russian": {"country": "ru", "lang": "ru"},
    "Slovak": {"country": "sk", "lang": "sk"},
    "Thai": {"country": "th", "lang": "th"},
    "Turkish": {"country": "tr", "lang": "tr"},
    "Ukrainian": {"country": "ua", "lang": "uk"},
    "Finnish": {"country": "fi", "lang": "fi"},
    "French": {"country": "fr", "lang": "fr"},
    "French (Canada)": {"country": "ca", "lang": "fr-CA"},
    "Hindi": {"country": "in", "lang": "hi"},
    "Croatian": {"country": "hr", "lang": "hr"},
    "Czech": {"country": "cz", "lang": "cs"},
    "Swedish": {"country": "se", "lang": "sv"},
    "Japanese": {"country": "jp", "lang": "ja"},
}

APP_STORE_CATEGORIES = {
    "All": "all",
    "Books": "books",
    "Business": "business",
    "Education": "education",
    "Entertainment": "entertainment",
    "Finance": "finance",
    "Games": "games",
    "Health & Fitness": "health-fitness",
    "Lifestyle": "lifestyle",
    "Music": "music",
    "Photo & Video": "photo-video",
    "Productivity": "productivity",
    "Social Networking": "social-networking",
    "Sports": "sports",
    "Travel": "travel",
    "Utilities": "utilities",
}

GOOGLE_PLAY_CATEGORIES = {
    "ALL": "ALL",
    "ART_AND_DESIGN": "ART_AND_DESIGN",
    "AUTO_AND_VEHICLES": "AUTO_AND_VEHICLES",
    "BUSINESS": "BUSINESS",
    "EDUCATION": "EDUCATION",
    "ENTERTAINMENT": "ENTERTAINMENT",
    "FINANCE": "FINANCE",
    "GAME": "GAME",
    "HEALTH_AND_FITNESS": "HEALTH_AND_FITNESS",
    "LIFESTYLE": "LIFESTYLE",
    "MUSIC_AND_AUDIO": "MUSIC_AND_AUDIO",
    "PHOTOGRAPHY": "PHOTOGRAPHY",
    "PRODUCTIVITY": "PRODUCTIVITY",
    "SHOPPING": "SHOPPING",
    "SOCIAL": "SOCIAL",
    "SPORTS": "SPORTS",
    "TOOLS": "TOOLS",
    "TRAVEL_AND_LOCAL": "TRAVEL_AND_LOCAL",
    "VIDEO_PLAYERS": "VIDEO_PLAYERS",
}


def normalize_text(text: str) -> list[str]:
    text = re.sub(r"https?://\S+|www\.\S+", " ", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b[a-z0-9][a-z0-9\-]{0,62}\.(com|net|org|io|ru|co|app|dev|ai|info)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    words = re.findall(r"[^\W\d_]+", text.lower(), flags=re.UNICODE)
    stop_words = STOP_WORDS | STOP_WORDS_EXTRA
    def looks_like_adjective(word: str) -> bool:
        return word.endswith(ADJECTIVE_SUFFIXES_EN) or word.endswith(
            ADJECTIVE_SUFFIXES_RU
        )
    words = [
        w
        for w in words
        if w
        and len(w) >= 3
        and w not in stop_words
        and w not in NOISE_KEYWORDS
        and not looks_like_adjective(w)
        and not w.isnumeric()
    ]
    return words


def appstore_locale_looks_english(apps: list[dict], lang_code: str) -> bool:
    base_lang = (lang_code or "").split("-", 1)[0].lower()
    if base_lang not in NON_LATIN_LANG_BASES:
        return False

    sample_text = " ".join(
        f"{app.get('title', '')} {app.get('subtitle', '')}".strip()
        for app in apps[:50]
    )
    if not sample_text:
        return False

    ascii_tokens = re.findall(r"\b[a-z]{3,}\b", sample_text.lower())
    non_ascii_chars = re.findall(r"[^\x00-\x7F]", sample_text)

    # Heuristic: for non-Latin locales, mostly ASCII words indicates fallback to EN metadata.
    return len(ascii_tokens) >= 20 and len(ascii_tokens) > (len(non_ascii_chars) * 2)


def normalize_ios_category(category: str) -> str:
    if not category.strip():
        return "all"
    return category.strip().lower().replace(" ", "-")


def normalize_gp_category(category: str) -> str:
    if not category.strip():
        return "ALL"
    return category.strip().upper().replace(" ", "_")


def normalize_gp_lang(lang_code: str) -> str:
    lang = (lang_code or "en").replace("-", "_")
    allowed_regional = {"zh_CN", "zh_TW", "pt_BR", "pt_PT", "es_419", "fr_CA"}
    if lang in allowed_regional:
        return lang
    return lang.split("_", 1)[0]


def get_appstore_web_localized_fields(app_id: str, country_code: str) -> tuple[str, str]:
    url = f"https://apps.apple.com/{country_code}/app/id{app_id}"
    try:
        response = requests.get(url, timeout=12, headers=REQUEST_HEADERS)
        response.raise_for_status()
        html = response.text
    except requests.RequestException:
        return "", ""

    h1_match = re.search(
        r'<h1[^>]*product-header__title[^>]*>(.*?)</h1>',
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not h1_match:
        return "", ""

    h1 = h1_match.group(1)
    subtitle_match = re.search(
        r"<span[^>]*>(.*?)</span>", h1, flags=re.IGNORECASE | re.DOTALL
    )
    subtitle = ""
    if subtitle_match:
        subtitle = re.sub(r"<[^>]+>", " ", subtitle_match.group(1))
        subtitle = html_lib.unescape(re.sub(r"\s+", " ", subtitle)).strip()

    title_no_span = re.sub(
        r"<span[^>]*>.*?</span>", " ", h1, flags=re.IGNORECASE | re.DOTALL
    )
    title = re.sub(r"<[^>]+>", " ", title_no_span)
    title = html_lib.unescape(re.sub(r"\s+", " ", title)).strip()
    return title, subtitle


def fetch_ios_top_free(category: str, top_n: int, country: str):
    slug = normalize_ios_category(category)
    url = (
        f"https://rss.applemarketingtools.com/api/v2/{country}/apps/top-free/50/{slug}.json"
    )
    try:
        response = requests.get(url, timeout=15, headers=REQUEST_HEADERS)
        if response.status_code == 404:
            raise requests.HTTPError("404", response=response)
        response.raise_for_status()
        payload = response.json()
        results = payload.get("feed", {}).get("results", [])
    except requests.exceptions.SSLError as exc:
        raise RuntimeError(
            "SSL error while connecting to Apple RSS. "
            "This is usually caused by a network proxy/firewall or TLS issue. "
            f"Try a different network or VPN, then retry. (url={url})"
        ) from exc
    except requests.RequestException:
        results = []
    except ValueError as exc:
        raise RuntimeError("Failed to parse App Store response as JSON.") from exc

    if not results:
        itunes_url = f"https://itunes.apple.com/{country}/rss/topfreeapplications/limit=50/json"
        if category.strip().isdigit():
            itunes_url = (
                f"https://itunes.apple.com/{country}/rss/topfreeapplications/"
                f"limit=50/genre={category.strip()}/json"
            )
        try:
            response = requests.get(itunes_url, timeout=15, headers=REQUEST_HEADERS)
            response.raise_for_status()
            payload = response.json()
            results = payload.get("feed", {}).get("entry", [])
        except requests.RequestException as exc:
            results = []
        except ValueError as exc:
            raise RuntimeError("Failed to parse App Store response as JSON.") from exc

    if not results:
        raise RuntimeError(
            f"No App Store chart data for country '{country}' and category '{slug}'. "
            "Try another category or country."
        )

    apps = []
    for item in results[:top_n]:
        if "name" in item:
            title = item.get("name", "").strip()
            developer = item.get("artistName", "").strip()
            subtitle = (item.get("subtitle") or "").strip()
        else:
            title = (
                item.get("trackName")
                or (item.get("im:name") or {}).get("label", "")
            ).strip()
            developer = (
                item.get("sellerName")
                or (item.get("im:artist") or {}).get("label", "")
            ).strip()
            subtitle = (item.get("subtitle") or "").strip()
        apps.append({"title": title, "developer": developer, "subtitle": subtitle})
    return apps


def fetch_gp_top_free(
    category: str,
    top_n: int,
    country: str,
    lang_code: str,
    include_description: bool,
):
    cat = normalize_gp_category(category)
    gp_lang = normalize_gp_lang(lang_code)
    try:
        if _GP_MODE == "leaderboard":
            results = leaderboard(cat.upper(), country=country, n_items=top_n)
        elif _GP_MODE == "list":
            results = gp_list(
                category=cat,
                collection="TOP_FREE",
                country=country,
                num=top_n,
            )
        else:
            category_query_map = {
                "ALL": "top free apps",
                "ART_AND_DESIGN": "art design",
                "BUSINESS": "business app",
                "EDUCATION": "education app",
                "ENTERTAINMENT": "entertainment app",
                "FINANCE": "finance app",
                "GAME": "game",
                "HEALTH_AND_FITNESS": "health fitness",
                "LIFESTYLE": "lifestyle app",
                "MUSIC_AND_AUDIO": "music audio",
                "PHOTOGRAPHY": "photo editor",
                "PRODUCTIVITY": "productivity app",
                "SHOPPING": "shopping app",
                "SOCIAL": "social app",
                "SPORTS": "sports app",
                "TOOLS": "tools app",
                "TRAVEL_AND_LOCAL": "travel app",
                "VIDEO_PLAYERS": "video player",
            }
            query = category_query_map.get(cat, cat.replace("_", " ").lower())
            results = gp_search(
                query,
                n_hits=max(top_n * 2, 40),
                lang=gp_lang,
                country=country,
            )
    except Exception as exc:
        raise RuntimeError(f"Failed to fetch Google Play data: {exc}") from exc

    apps = []
    seen = set()
    for item in results:
        title = (item.get("title") or "").strip()
        developer = (item.get("developer") or "").strip()
        subtitle = item.get("summary") or ""
        description = ""
        app_id = item.get("appId")
        if app_id in seen:
            continue
        if app_id:
            seen.add(app_id)
        # If include_description is off, use only title + short summary.
        # If include_description is on, enrich with full description via app details.
        if app_id and include_description:
            app_id = item.get("appId")
            try:
                details = gp_app(app_id, lang=gp_lang, country=country)
                title = (details.get("title") or title).strip()
                developer = (details.get("developer") or developer).strip()
                subtitle = details.get("summary") or subtitle
                description = (
                    details.get("description")
                    or details.get("descriptionHTML")
                    or ""
                )
            except Exception:
                pass
        apps.append({"title": title, "developer": developer, "subtitle": subtitle})
        if description:
            apps[-1]["description"] = description
        if len(apps) >= top_n:
            break
    return apps


def extract_keywords(apps: list[dict]) -> Counter:
    tokens: list[str] = []
    for app in apps:
        title = app.get("title", "")
        subtitle = app.get("subtitle", "")
        description = app.get("description", "")
        tokens.extend(normalize_text(f"{title} {subtitle} {description}"))
    return Counter(tokens)


def counter_to_rows(counter: Counter, limit: int = 20) -> list[dict]:
    rows = []
    for keyword, count in counter.most_common(limit):
        rows.append({"keyword": keyword, "count": count})
    return rows


def save_history(rows: list[dict], platform: str):
    timestamp = datetime.now(timezone.utc).isoformat()
    is_new_file = not HISTORY_PATH.exists()
    with HISTORY_PATH.open("a", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["timestamp", "platform", "keyword", "count"]
        )
        if is_new_file:
            writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "timestamp": timestamp,
                    "platform": platform,
                    "keyword": row["keyword"],
                    "count": row["count"],
                }
            )


def rows_to_csv(rows: list[dict]) -> str:
    output = io.StringIO()
    if not rows:
        return ""
    writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


@st.cache_data(show_spinner=False)
def translate_keyword_to_en(keyword: str, source_lang: str) -> str:
    url = "https://api.mymemory.translated.net/get"
    normalized_source = source_lang or "en"
    params = {"q": keyword, "langpair": f"{normalized_source}|en"}
    try:
        response = requests.get(url, params=params, timeout=8, headers=REQUEST_HEADERS)
        response.raise_for_status()
        payload = response.json()
        if payload.get("responseStatus") != 200:
            # Retry with base language if locale is regional (e.g., pt-BR -> pt).
            if "-" in normalized_source:
                base_lang = normalized_source.split("-", 1)[0]
                retry_params = {"q": keyword, "langpair": f"{base_lang}|en"}
                retry_response = requests.get(
                    url, params=retry_params, timeout=8, headers=REQUEST_HEADERS
                )
                retry_response.raise_for_status()
                retry_payload = retry_response.json()
                if retry_payload.get("responseStatus") != 200:
                    return keyword
                payload = retry_payload
            else:
                return keyword
        translated = (
            payload.get("responseData", {}).get("translatedText", "").strip()
        )
        return translated or keyword
    except Exception:
        return keyword


def add_english_translation(rows: list[dict], source_lang: str) -> list[dict]:
    translated_rows = []
    for row in rows:
        translated_rows.append(
            {
                "keyword": row["keyword"],
                "keyword_en": translate_keyword_to_en(row["keyword"], source_lang),
                "count": row["count"],
            }
        )
    return translated_rows


def load_history() -> pd.DataFrame:
    if not HISTORY_PATH.exists():
        return pd.DataFrame()
    with HISTORY_PATH.open(newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    df["count"] = pd.to_numeric(df["count"], errors="coerce").fillna(0).astype(int)
    df["date"] = df["timestamp"].dt.date
    return df


def parse_competitor_ids(text: str, uploaded_csv) -> list[str]:
    ids = [line.strip() for line in text.splitlines() if line.strip()]
    if uploaded_csv is not None:
        try:
            df = pd.read_csv(uploaded_csv, dtype=str)
            if not df.empty:
                ids.extend([str(v).strip() for v in df.iloc[:, 0].tolist() if str(v).strip()])
        except Exception:
            pass
    unique_ids = []
    seen = set()
    for item in ids:
        if item not in seen:
            seen.add(item)
            unique_ids.append(item)
    return unique_ids


def sanitize_competitor_ids(ids: list[str], platform: str) -> tuple[list[str], int]:
    cleaned: list[str] = []
    skipped = 0
    seen = set()
    if platform == "App Store":
        for raw in ids:
            candidate = raw.strip()
            if candidate.isdigit() and len(candidate) >= 8:
                if candidate not in seen:
                    seen.add(candidate)
                    cleaned.append(candidate)
                continue
            # Try to recover an App Store ID from noisy text (e.g. pasted terminal logs).
            match = re.search(r"\b\d{8,}\b", candidate)
            if match:
                app_id = match.group(0)
                if app_id not in seen:
                    seen.add(app_id)
                    cleaned.append(app_id)
            else:
                skipped += 1
    else:
        for raw in ids:
            candidate = raw.strip()
            if re.match(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$", candidate):
                if candidate not in seen:
                    seen.add(candidate)
                    cleaned.append(candidate)
            else:
                skipped += 1
    return cleaned, skipped


def get_competitor_data(app_id: str, country_code: str):
    url = f"https://itunes.apple.com/lookup?id={app_id}&country={country_code}"
    try:
        response = requests.get(url, timeout=15, headers=REQUEST_HEADERS)
        response.raise_for_status()
        payload = response.json()
        if payload.get("resultCount", 0) > 0:
            return payload["results"][0]
        return None
    except (requests.RequestException, ValueError):
        return None


def fetch_competitors(
    platform: str,
    ids: list[str],
    country_code: str,
    lang_code: str,
    include_description: bool,
):
    rows = []
    errors = []
    ids, skipped = sanitize_competitor_ids(ids, platform)
    gp_lang = normalize_gp_lang(lang_code)
    if skipped:
        errors.append(f"Skipped {skipped} invalid ID rows.")

    if platform == "App Store":
        for app_id in ids:
            item = get_competitor_data(app_id, country_code)
            if not item:
                errors.append(
                    f"Error: ID {app_id} not found in {country_code.upper()} store."
                )
                continue
            try:
                localized_title, localized_subtitle = get_appstore_web_localized_fields(
                    app_id, country_code
                )
                rows.append(
                    {
                        "Icon": item.get("artworkUrl100", ""),
                        "title": localized_title or item.get("trackName", ""),
                        "developer": item.get("sellerName", ""),
                        "subtitle": localized_subtitle,
                        "version": item.get("version", ""),
                        "rating": item.get("averageUserRating", ""),
                        "last_updated": item.get("currentVersionReleaseDate", ""),
                        "id": app_id,
                    }
                )
            except Exception:
                errors.append(f"Network error for App Store ID {app_id}.")
    else:
        for package_id in ids:
            try:
                item = gp_app(package_id, lang=gp_lang, country=country_code)
                description = item.get("description", "") if include_description else ""
                rows.append(
                    {
                        "Icon": item.get("icon", ""),
                        "title": item.get("title", ""),
                        "developer": item.get("developer", ""),
                        "subtitle": item.get("summary", ""),
                        "description": description,
                        "version": item.get("version", ""),
                        "rating": item.get("score", ""),
                        "last_updated": item.get("updated", ""),
                        "id": package_id,
                    }
                )
            except Exception:
                errors.append(f"Failed to fetch Google Play ID {package_id}.")
    return rows, errors


def main():
    st.set_page_config(
        page_title="ASO Keyword Spy Tool",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    custom_css = r'''<style>
    :root {
        --text-color-soft: #2f3440;
        --glass-bg: rgba(255, 255, 255, 0.52);
        --glass-border: rgba(255, 255, 255, 0.86);
        --glass-shadow: 0 10px 28px rgba(77, 88, 122, 0.14);
        --panel-bg: rgba(239, 245, 255, 0.92);
        --panel-border: #64748b;
        --button-secondary-bg: #e7edf6;
        --button-secondary-hover: #f1eaff;
        --button-secondary-text: #2f3440;
        --button-primary-bg: linear-gradient(120deg, #c9e7ff 0%, #ddd3ff 100%);
        --button-primary-hover: linear-gradient(120deg, #b6ddff 0%, #ccc0ff 100%);
        --button-primary-text: #5a6373;
        --tab-border: rgba(100, 116, 139, 0.25);
        --tab-hover: #f1eaff;
        --app-bg: linear-gradient(140deg, #edf6ff 0%, #f4efff 100%);
    }

    .stApp,
    [data-testid="stAppViewContainer"],
    [data-testid="stMain"],
    [data-testid="stMainBlockContainer"] {
        background: var(--app-bg) !important;
        color: var(--text-color-soft) !important;
    }

    .stApp * {
        color: var(--text-color-soft);
    }

    header[data-testid="stHeader"],
    [data-testid="stToolbar"],
    #MainMenu,
    footer {
        background: transparent !important;
        box-shadow: none !important;
        border: 0 !important;
    }

    [data-testid="stSidebar"],
    [data-testid="stSidebar"] > div,
    [data-testid="stSidebarContent"] {
        background: transparent !important;
        border: 0 !important;
    }

    [data-testid="stSidebar"] > div > div {
        background: var(--glass-bg) !important;
        backdrop-filter: blur(18px) saturate(140%) !important;
        -webkit-backdrop-filter: blur(18px) saturate(140%) !important;
        border: 1px solid var(--glass-border) !important;
        box-shadow: var(--glass-shadow) !important;
        border-radius: 14px !important;
    }

    .stTextInput > div > div,
    .stNumberInput > div > div,
    .stTextArea > div > div,
    .stFileUploader > div > div,
    .stSelectbox div[data-baseweb="select"] > div,
    .stMultiSelect div[data-baseweb="select"] > div {
        background: var(--panel-bg) !important;
        border: 2px solid var(--panel-border) !important;
        border-radius: 10px !important;
    }

    .stTextInput > div > div,
    .stNumberInput > div > div,
    .stTextArea > div > div,
    .stFileUploader > div > div {
        padding: 0.4rem 0.6rem !important;
    }

    .stSelectbox div[data-baseweb="select"] > div,
    .stMultiSelect div[data-baseweb="select"] > div {
        min-height: 48px !important;
        padding: 0 10px !important;
        display: flex !important;
        align-items: center !important;
    }

    .stSelectbox div[data-baseweb="select"] span,
    .stMultiSelect div[data-baseweb="select"] span,
    input,
    textarea {
        color: var(--text-color-soft) !important;
        -webkit-text-fill-color: var(--text-color-soft) !important;
        line-height: 1.25 !important;
    }

    .stSelectbox div[data-baseweb="select"] span,
    .stMultiSelect div[data-baseweb="select"] span {
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
    }

    ul[data-baseweb="menu"],
    [role="listbox"] {
        background: var(--panel-bg) !important;
        border: 2px solid var(--panel-border) !important;
        border-radius: 10px !important;
    }

    li[data-baseweb="menu-item"],
    [role="option"] {
        background: var(--panel-bg) !important;
        color: var(--text-color-soft) !important;
    }

    .stButton > button {
        background: var(--button-secondary-bg) !important;
        color: var(--button-secondary-text) !important;
        border: 2px solid var(--panel-border) !important;
        border-radius: 18px !important;
        min-height: 42px !important;
        padding: 0.6rem 1rem !important;
        line-height: 1.2 !important;
        font-weight: 700 !important;
        white-space: normal !important;
        overflow-wrap: anywhere !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        box-shadow: none !important;
    }

    .stButton > button[kind="primary"] {
        background: var(--button-primary-bg) !important;
        color: var(--button-primary-text) !important;
        border-color: #93b1d6 !important;
    }

    .stButton > button:hover {
        background: var(--button-secondary-hover) !important;
    }

    .stButton > button[kind="primary"]:hover {
        background: var(--button-primary-hover) !important;
        border-color: #7f9dc4 !important;
    }

    .stRadio input[type="radio"] {
        accent-color: #7aa7d9 !important;
    }

    .stSlider [data-baseweb="slider"] [role="slider"] {
        background: #87add6 !important;
        border: 2px solid #6f95bf !important;
    }

    .stSlider [data-baseweb="slider"] > div > div {
        background: #9bbbdc !important;
    }

    .stTabs [data-baseweb="tab-list"] {
        border: 0 !important;
        border-bottom: 0 !important;
        background: transparent !important;
        border-radius: 0 !important;
        padding: 0 !important;
        gap: 8px !important;
        box-shadow: none !important;
    }

    .stTabs [data-baseweb="tab"] {
        color: var(--text-color-soft) !important;
        font-weight: 600 !important;
        border-radius: 999px !important;
        padding: 0.45rem 0.9rem !important;
        background: rgba(255, 255, 255, 0.68) !important;
        border: 2px solid var(--tab-border) !important;
    }

    .stTabs [data-baseweb="tab"]:hover {
        background: var(--tab-hover) !important;
        border-color: rgba(147, 175, 214, 0.6) !important;
    }

    .stTabs [aria-selected="true"] {
        color: var(--text-color-soft) !important;
        font-weight: 800 !important;
        border-bottom: 0 !important;
        box-shadow: none !important;
        background: rgba(255, 255, 255, 0.9) !important;
        border-color: rgba(122, 167, 217, 0.55) !important;
    }

    .stTabs [data-baseweb="tab"]::after,
    .stTabs [data-baseweb="tab-highlight"] {
        display: none !important;
    }

    .stAlert {
        border: 2px solid var(--panel-border) !important;
        border-radius: 10px !important;
        background: var(--glass-bg) !important;
        backdrop-filter: blur(14px) !important;
    }

    .footer-text {
        width: 100%;
        text-align: center;
        color: var(--text-color-soft) !important;
        font-weight: 700 !important;
        padding: 20px 0;
        margin-top: 24px;
    }
    </style>'''

    st.markdown(custom_css, unsafe_allow_html=True)

    st.title("ASO Keyword Spy Tool")
    st.caption("Analyze top free apps to uncover keyword trends.")
    # Debug path removed for cleaner UI

    with st.sidebar:
        st.header("Filters")
        platform = st.selectbox("Platform", ["App Store", "Google Play"], index=0)
        if platform == "App Store":
            locale_options = APP_STORE_LOCALES
            default_locale = "Russian"
        else:
            locale_options = GOOGLE_PLAY_LOCALES
            default_locale = "Russian"
        locale_labels = list(locale_options.keys())
        locale_label = st.selectbox(
            "Locale",
            locale_labels,
            index=locale_labels.index(default_locale)
            if default_locale in locale_labels
            else 0,
        )
        country_code = locale_options[locale_label]["country"]
        lang_code = locale_options[locale_label]["lang"]
        if platform == "App Store":
            st.caption(
                "App Store chart feed is storefront-based. Locale maps to the closest storefront."
            )

        mode = st.radio("Mode", ["Top Charts", "Competitors"], horizontal=True)

        if mode == "Top Charts":
            if platform == "App Store":
                category_label = st.selectbox(
                    "Category",
                    list(APP_STORE_CATEGORIES.keys()) + ["Custom"],
                    index=0,
                )
                if category_label == "Custom":
                    category = st.text_input("Custom Category Slug", value="")
                else:
                    category = APP_STORE_CATEGORIES[category_label]
            else:
                category_label = st.selectbox(
                    "Category",
                    list(GOOGLE_PLAY_CATEGORIES.keys()) + ["Custom"],
                    index=0,
                )
                if category_label == "Custom":
                    category = st.text_input("Custom Category", value="")
                else:
                    category = GOOGLE_PLAY_CATEGORIES[category_label]
        else:
            category = ""

        top_n = st.slider("Top N", min_value=10, max_value=50, value=20, step=1)
        include_description = False
        if platform == "Google Play":
            include_description = st.checkbox(
                "Include Google Play descriptions (slower)", value=True
            )

        competitor_ids_text = ""
        competitor_csv = None
        if mode == "Competitors":
            st.markdown("**Competitor Collection**")
            competitor_ids_text = st.text_area(
                "App IDs (one per line)",
                placeholder="App Store: 1234567890\nGoogle Play: com.example.app",
                height=120,
            )
            competitor_csv = st.file_uploader(
                "Upload CSV (single column of IDs)", type=["csv"]
            )

        run = st.button("Run Analysis", type="primary")

        if mode == "Competitors":
            ids_for_export = parse_competitor_ids(competitor_ids_text, competitor_csv)
            if ids_for_export:
                csv_payload = io.StringIO()
                writer = csv.writer(csv_payload)
                writer.writerow(["id"])
                writer.writerows([[value] for value in ids_for_export])
                st.download_button(
                    "Save Competitors CSV",
                    data=csv_payload.getvalue(),
                    file_name="my_competitors.csv",
                    mime="text/csv",
                )

        st.markdown(
            """
            **Category hints**
            - App Store: use a slug like `all`, `games`, `music`, `finance`.
            - Google Play: use a category like `ALL`, `GAME`, `FINANCE`.
            """
        )

    tab_analysis, tab_history = st.tabs(["Analysis", "History"])

    with tab_analysis:
        if not run:
            st.info("Set filters in the sidebar, then click Run Analysis.")
        else:
            with st.spinner("Fetching and analyzing data..."):
                try:
                    analysis_timestamp = datetime.now(timezone.utc)
                    if mode == "Competitors":
                        competitor_ids = parse_competitor_ids(
                            competitor_ids_text, competitor_csv
                        )
                        if not competitor_ids:
                            st.warning("Please provide at least one competitor ID.")
                            return
                        rows, errors = fetch_competitors(
                            platform,
                            competitor_ids,
                            country_code,
                            lang_code,
                            include_description,
                        )
                        if errors:
                            for error_msg in errors:
                                st.error(error_msg)
                        apps = rows
                    else:
                        if platform == "App Store":
                            apps = fetch_ios_top_free(category, top_n, country_code)
                            if appstore_locale_looks_english(apps, lang_code):
                                st.warning(
                                    "App Store returned mostly English metadata for this locale. "
                                    "This storefront may not expose full localized chart text via public API."
                                )
                        else:
                            if _GP_MODE == "search":
                                st.warning(
                                    "Google Play is using search fallback. "
                                    "Country-specific top charts may be less precise with this library version."
                                )
                            apps = fetch_gp_top_free(
                                category, top_n, country_code, lang_code, include_description
                            )
                except RuntimeError as exc:
                    st.error(str(exc))
                    return

                if not apps:
                    st.warning("No apps were returned for the selected filters.")
                    return

                keyword_counts = extract_keywords(apps)
                top_keywords = counter_to_rows(keyword_counts, limit=20)
                if not lang_code.startswith("en"):
                    top_keywords = add_english_translation(top_keywords, lang_code)

                try:
                    save_history(top_keywords, platform)
                except OSError as exc:
                    st.warning(f"Unable to save history file: {exc}")

            st.caption(f"Analysis timestamp (UTC): {analysis_timestamp.isoformat()}")

            st.subheader("Top Keywords")
            keyword_df = pd.DataFrame(top_keywords)
            keyword_columns = {
                "keyword": st.column_config.TextColumn("keyword", width="small"),
                "count": st.column_config.NumberColumn("count", width="small"),
            }
            if "keyword_en" in keyword_df.columns:
                keyword_columns["keyword_en"] = st.column_config.TextColumn(
                    "keyword_en", width="large"
                )
            st.dataframe(
                keyword_df,
                use_container_width=True,
                hide_index=True,
                column_config=keyword_columns,
            )
            csv_data = rows_to_csv(top_keywords)
            st.download_button(
                "Download Keywords CSV",
                data=csv_data,
                file_name="aso_keywords.csv",
                mime="text/csv",
            )

            st.subheader("Analyzed Apps")
            apps_df = pd.DataFrame(
                [
                    {
                        "Title": app.get("title", ""),
                        "Subtitle": app.get("subtitle", ""),
                        "Developer": app.get("developer", ""),
                    }
                    for app in apps
                ]
            )
            st.dataframe(apps_df, use_container_width=True, hide_index=True)

    with tab_history:
        st.subheader("Keyword Trends")
        history_df = load_history()
        if history_df.empty:
            st.info("No history data yet. Run an analysis to start tracking trends.")
        else:
            platform_filter = st.selectbox(
                "Platform",
                ["All"] + sorted(history_df["platform"].dropna().unique().tolist()),
                index=0,
            )
            keyword_filter = st.selectbox(
                "Keyword",
                sorted(history_df["keyword"].dropna().unique().tolist()),
                index=0,
            )

            filtered = history_df.copy()
            if platform_filter != "All":
                filtered = filtered[filtered["platform"] == platform_filter]
            filtered = filtered[filtered["keyword"] == keyword_filter]

            if filtered.empty:
                st.warning("No history rows match the selected filters.")
            else:
                trend = (
                    filtered.groupby("date", as_index=False)["count"]
                    .sum()
                    .sort_values("date")
                    .set_index("date")
                )
                st.line_chart(trend)
                st.table(filtered.sort_values("timestamp", ascending=False))

    st.markdown(
        '<div class="footer-text">Developed by Miliausha Musina 2023</div>',
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
