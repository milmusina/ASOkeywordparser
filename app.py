import csv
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
}

HISTORY_PATH = Path("aso_history.csv")

REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (ASO Keyword Spy Tool)",
    "Accept": "application/json",
}

COUNTRIES = {
    "Russia (ru)": "ru",
    "United States (us)": "us",
    "United Kingdom (gb)": "gb",
    "Germany (de)": "de",
    "France (fr)": "fr",
    "Japan (jp)": "jp",
    "South Korea (kr)": "kr",
    "Brazil (br)": "br",
    "India (in)": "in",
    "Canada (ca)": "ca",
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
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    words = [w for w in text.split() if w and w not in STOP_WORDS]
    return words


def normalize_ios_category(category: str) -> str:
    if not category.strip():
        return "all"
    return category.strip().lower().replace(" ", "-")


def normalize_gp_category(category: str) -> str:
    if not category.strip():
        return "ALL"
    return category.strip().upper().replace(" ", "_")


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
        term = category.strip() or "apps"
        search_url = (
            "https://itunes.apple.com/search?"
            f"term={requests.utils.quote(term)}&media=software&entity=software"
            f"&country={country}&limit=50"
        )
        try:
            response = requests.get(search_url, timeout=15, headers=REQUEST_HEADERS)
            response.raise_for_status()
            payload = response.json()
            results = payload.get("results", [])
        except requests.RequestException as exc:
            raise RuntimeError(
                "Network error while fetching App Store data: "
                f"{exc} (url={search_url})"
            ) from exc
        except ValueError as exc:
            raise RuntimeError("Failed to parse App Store response as JSON.") from exc

    apps = []
    for item in results[:top_n]:
        if "name" in item:
            title = item.get("name", "").strip()
            developer = item.get("artistName", "").strip()
            subtitle = item.get("description", "")
        else:
            title = (
                item.get("trackName")
                or (item.get("im:name") or {}).get("label", "")
            ).strip()
            developer = (
                item.get("sellerName")
                or (item.get("im:artist") or {}).get("label", "")
            ).strip()
            subtitle = (
                item.get("description")
                or (item.get("summary") or {}).get("label", "")
                or ""
            )
        apps.append({"title": title, "developer": developer, "subtitle": subtitle})
    return apps


def fetch_gp_top_free(category: str, top_n: int, country: str, include_description: bool):
    cat = normalize_gp_category(category)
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
            query = cat if cat and cat != "ALL" else "top free"
            results = gp_search(query, n_hits=top_n, country=country)
    except Exception as exc:
        raise RuntimeError(f"Failed to fetch Google Play data: {exc}") from exc

    apps = []
    for item in results:
        title = (item.get("title") or "").strip()
        developer = (item.get("developer") or "").strip()
        subtitle = item.get("summary") or ""
        description = item.get("description") or item.get("descriptionHTML") or ""
        if include_description and not description:
            app_id = item.get("appId")
            if app_id:
                try:
                    details = gp_app(app_id, country=country)
                    description = (
                        details.get("description")
                        or details.get("descriptionHTML")
                        or details.get("summary")
                        or ""
                    )
                except Exception:
                    description = ""
        apps.append({"title": title, "developer": developer, "subtitle": subtitle})
        if description:
            apps[-1]["description"] = description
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
    writer = csv.DictWriter(output, fieldnames=["keyword", "count"])
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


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


def fetch_competitors(platform: str, ids: list[str], country: str):
    rows = []
    errors = []
    if platform == "App Store":
        for app_id in ids:
            if not app_id.isdigit():
                errors.append(f"Invalid App Store ID: {app_id}")
                continue
            url = f"https://itunes.apple.com/lookup?id={app_id}&country={country}"
            try:
                response = requests.get(url, timeout=15, headers=REQUEST_HEADERS)
                response.raise_for_status()
                payload = response.json()
                results = payload.get("results", [])
                if not results:
                    errors.append(f"No App Store result for ID {app_id}.")
                    continue
                item = results[0]
                rows.append(
                    {
                        "Icon": item.get("artworkUrl100", ""),
                        "title": item.get("trackName", ""),
                        "developer": item.get("sellerName", ""),
                        "subtitle": item.get("description", ""),
                        "version": item.get("version", ""),
                        "rating": item.get("averageUserRating", ""),
                        "last_updated": item.get("currentVersionReleaseDate", ""),
                        "id": app_id,
                    }
                )
            except requests.RequestException:
                errors.append(f"Network error for App Store ID {app_id}.")
            except ValueError:
                errors.append(f"Invalid JSON for App Store ID {app_id}.")
    else:
        for package_id in ids:
            try:
                item = gp_app(package_id, country=country)
                rows.append(
                    {
                        "Icon": item.get("icon", ""),
                        "title": item.get("title", ""),
                        "developer": item.get("developer", ""),
                        "subtitle": item.get("summary", ""),
                        "description": item.get("description", ""),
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
    /* 1. GLOBAL LIGHT THEME & RESET */
    .stApp {
        background-color: #ffffff !important;
        color: #2d3436 !important;
    }

    /* 2. SIDEBAR & INPUTS - FORCE LIGHT */
    /* Target all input widgets in the sidebar and main area */
    .stSelectbox > div > div,
    .stMultiSelect > div > div,
    .stTextInput > div > div,
    .stNumberInput > div > div,
    .stTextArea > div > div {
        background-color: #f0f2f6 !important; /* Light gray background */
        color: #2d3436 !important; /* Dark text */
        border: 1px solid #e0e0e0 !important;
        border-radius: 8px !important;
    }
    
    /* Fix the text color inside the inputs */
    .stSelectbox div[data-baseweb="select"] span,
    .stMultiSelect div[data-baseweb="select"] span,
    input.st-ae, textarea.st-ae {
        color: #2d3436 !important;
        -webkit-text-fill-color: #2d3436 !important;
    }

    /* 3. DROPDOWN MENUS - NO MORE DARK POPOVERS */
    /* Target the dropdown list that appears when clicking a selectbox */
    ul[data-baseweb="menu"] {
        background-color: #ffffff !important;
        border: 1px solid #e0e0e0 !important;
    }
    /* Target options inside the dropdown */
    li[data-baseweb="menu-item"] {
        background-color: #ffffff !important;
        color: #2d3436 !important;
    }
    /* Hover state for options */
    li[data-baseweb="menu-item"]:hover,
    li[data-baseweb="menu-item"]:focus {
        background-color: #f0f2f6 !important;
    }

    /* 4. BUTTONS - CLEAN & NO OVERLAPS */
    .stButton > button {
        background-color: #f0f2f6 !important;
        color: #2d3436 !important;
        border: 1px solid #e0e0e0 !important;
        border-radius: 8px !important;
        padding: 0.5rem 1rem !important; /* Ensure space around text */
        font-weight: 500 !important;
        box-shadow: none !important;
        white-space: nowrap !important; /* Prevent awkward text wrapping */
    }
    .stButton > button:hover {
        background-color: #e0e0e0 !important;
        border-color: #d0d0d0 !important;
    }
    /* Primary button (like "Run Analysis") */
    .stButton > button[kind="primary"] {
        background-color: #3b82f6 !important; /* Soft blue */
        color: #ffffff !important;
        border: none !important;
    }
     .stButton > button[kind="primary"]:hover {
         background-color: #2563eb !important;
     }

    /* 5. CHARTS & PLOTS - MAKE THEM LIGHT */
    /* Force plot background to be transparent so it takes the app's light background */
    .js-plotly-plot .plotly, .js-plotly-plot .plot-container {
        background-color: rgba(0,0,0,0) !important;
    }
    /* Fix axis labels and title colors to be dark */
    .xtick text, .ytick text, .gtitle, .annotation-text {
        fill: #2d3436 !important;
        color: #2d3436 !important;
    }

    /* 6. TABS - CLEAN STYLING */
    .stTabs [data-baseweb="tab-list"] {
        border-bottom: 2px solid #f0f2f6 !important;
    }
    .stTabs [data-baseweb="tab"] {
        background-color: transparent !important;
        color: #9e9e9e !important;
        border: none !important;
    }
    .stTabs [aria-selected="true"] {
        color: #3b82f6 !important; /* Soft blue for active tab */
        border-bottom: 2px solid #3b82f6 !important;
    }

    /* 7. FOOTER - CLEAN & CENTERED */
    footer {
        visibility: hidden;
    }
    .footer-text {
        width: 100%;
        text-align: center;
        color: #9e9e9e;
        padding: 20px;
        font-size: 0.8rem;
        border-top: 1px solid #f0f2f6;
        margin-top: 30px;
    }
</style>'''

    st.markdown(custom_css, unsafe_allow_html=True)

    st.title("ASO Keyword Spy Tool")
    st.caption("Analyze top free apps to uncover keyword trends.")
    # Debug path removed for cleaner UI

    with st.sidebar:
        st.header("Filters")
        platform = st.selectbox("Platform", ["App Store", "Google Play"], index=0)
        country_label = st.selectbox(
            "Country",
            list(COUNTRIES.keys()),
            index=list(COUNTRIES.keys()).index("Russia (ru)"),
        )
        country_code = COUNTRIES[country_label]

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
        include_description = st.checkbox(
            "Include Google Play descriptions (slower)", value=False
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
                            platform, competitor_ids, country_code
                        )
                        if errors:
                            st.warning("Some IDs could not be fetched:")
                            st.write(errors)
                        apps = rows
                    else:
                        if platform == "App Store":
                            apps = fetch_ios_top_free(category, top_n, country_code)
                        else:
                            apps = fetch_gp_top_free(
                                category, top_n, country_code, include_description
                            )
                except RuntimeError as exc:
                    st.error(str(exc))
                    return

                if not apps:
                    st.warning("No apps were returned for the selected filters.")
                    return

                keyword_counts = extract_keywords(apps)
                top_keywords = counter_to_rows(keyword_counts, limit=20)

                try:
                    save_history(top_keywords, platform)
                except OSError as exc:
                    st.warning(f"Unable to save history file: {exc}")

            st.caption(f"Analysis timestamp (UTC): {analysis_timestamp.isoformat()}")
            col1, col2 = st.columns([1, 2])

            with col1:
                st.subheader("Top Keywords")
                st.table(top_keywords)
                csv_data = rows_to_csv(top_keywords)
                st.download_button(
                    "Download Keywords CSV",
                    data=csv_data,
                    file_name="aso_keywords.csv",
                    mime="text/csv",
                )

            with col2:
                st.subheader("Analyzed Apps")
                st.dataframe(
                    [{"Title": app["title"], "Developer": app["developer"]} for app in apps],
                    use_container_width=True,
                )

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
                st.dataframe(
                    filtered.sort_values("timestamp", ascending=False),
                    use_container_width=True,
                )

    st.markdown(
        '<div class="footer-text">Developed by Miliausha Musina 2023</div>',
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
