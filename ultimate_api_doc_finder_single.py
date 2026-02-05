"""
Ultimate API Doc Finder (single-file)
- Combined doc root discovery (Gemini + known roots + method_link fallback + manual overrides)
- SerpAPI method search with strict per-method limits and caching
- Optional OpenRouter validation with tight token limits
"""

import os
import json
import time
import re
import logging
import argparse
import hashlib
import sqlite3
from dataclasses import dataclass
from typing import Optional, Dict, List, Any, Tuple
from urllib.parse import urlparse, urljoin

import requests
from dotenv import load_dotenv

try:
    from bs4 import BeautifulSoup
except Exception:
    BeautifulSoup = None

try:
    from google import genai
    from google.genai import types
except Exception:
    genai = None
    types = None


load_dotenv()


def setup_logging(log_file: str) -> None:
    root = logging.getLogger()
    if root.handlers:
        return
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler()
        ]
    )


setup_logging("ultimate_api_doc_finder.log")


def normalize_service_name(name: str) -> str:
    if not name:
        return ""
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def is_placeholder_url(value: str) -> bool:
    if not value:
        return True
    v = value.strip().lower()
    if v in {"nan", "none", "null", "-"}:
        return True
    if "{{" in v or "}}" in v:
        return True
    return False


def normalize_url_like(value: str) -> Optional[str]:
    if not value:
        return None
    v = value.strip()
    if is_placeholder_url(v):
        return None
    if "://" not in v and "." in v and not v.startswith("/"):
        v = "https://" + v
    return v


def extract_domain_from_url(url: str) -> Optional[str]:
    if not url:
        return None
    try:
        parsed = urlparse(url)
        if parsed.netloc:
            return parsed.netloc
    except Exception:
        return None
    return None


def extract_path_terms(url: str) -> List[str]:
    if not url:
        return []
    url = normalize_url_like(url) or url
    try:
        parsed = urlparse(url)
        path = parsed.path or ""
    except Exception:
        return []

    terms: List[str] = []
    for seg in path.split("/"):
        seg = seg.strip()
        if not seg:
            continue
        if "{" in seg or "}" in seg:
            continue
        seg_lower = seg.lower()
        if "credential" in seg_lower or "data." in seg_lower:
            continue
        cleaned = re.sub(r"[^a-zA-Z0-9._-]", "", seg)
        if not cleaned:
            continue
        terms.append(cleaned)
    return terms


def extract_fragment_terms(url: str) -> List[str]:
    if not url:
        return []
    url = normalize_url_like(url) or url
    try:
        fragment = urlparse(url).fragment or ""
    except Exception:
        return []
    if not fragment:
        return []
    raw_tokens = re.split(r"[^a-zA-Z0-9._-]+", fragment)
    terms = [t for t in raw_tokens if t and len(t) >= 2]
    return terms[:8]


def build_method_id(service_name: str, method_name: str, method_link: Optional[str] = None) -> str:
    raw = "|".join([
        normalize_service_name(service_name),
        (method_name or "").strip().lower(),
        (method_link or "").strip().lower(),
    ])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


@dataclass
class Limits:
    serpapi_max_queries_per_method: int = 2
    serpapi_max_queries_total: int = 500
    serpapi_num_results: int = 5
    serpapi_request_delay: float = 0.5
    serpapi_max_retries: int = 2
    serpapi_cache_ttl_hours: int = 72

    gemini_max_requests: int = 200

    openrouter_max_requests: int = 200
    openrouter_max_tokens: int = 600
    openrouter_max_content_chars: int = 12000
    openrouter_request_delay: float = 1.0

    max_methods: int = 0
    min_score_to_validate: int = 0

    @classmethod
    def from_env(cls) -> "Limits":
        def _get_int(key: str, default: int) -> int:
            v = os.getenv(key)
            if v is None or v == "":
                return default
            try:
                return int(float(v))
            except Exception:
                return default

        def _get_float(key: str, default: float) -> float:
            v = os.getenv(key)
            if v is None or v == "":
                return default
            try:
                return float(v)
            except Exception:
                return default

        return cls(
            serpapi_max_queries_per_method=_get_int("SERPAPI_MAX_QUERIES_PER_METHOD", cls.serpapi_max_queries_per_method),
            serpapi_max_queries_total=_get_int("SERPAPI_MAX_QUERIES_TOTAL", cls.serpapi_max_queries_total),
            serpapi_num_results=_get_int("SERPAPI_NUM_RESULTS", cls.serpapi_num_results),
            serpapi_request_delay=_get_float("SERPAPI_REQUEST_DELAY", cls.serpapi_request_delay),
            serpapi_max_retries=_get_int("SERPAPI_MAX_RETRIES", cls.serpapi_max_retries),
            serpapi_cache_ttl_hours=_get_int("SERPAPI_CACHE_TTL_HOURS", cls.serpapi_cache_ttl_hours),

            gemini_max_requests=_get_int("GEMINI_MAX_REQUESTS", cls.gemini_max_requests),

            openrouter_max_requests=_get_int("OPENROUTER_MAX_REQUESTS", cls.openrouter_max_requests),
            openrouter_max_tokens=_get_int("OPENROUTER_MAX_TOKENS", cls.openrouter_max_tokens),
            openrouter_max_content_chars=_get_int("OPENROUTER_MAX_CONTENT_CHARS", cls.openrouter_max_content_chars),
            openrouter_request_delay=_get_float("OPENROUTER_REQUEST_DELAY", cls.openrouter_request_delay),

            max_methods=_get_int("MAX_METHODS", cls.max_methods),
            min_score_to_validate=_get_int("MIN_SCORE_TO_VALIDATE", cls.min_score_to_validate),
        )


class APIBudget:
    def __init__(self, serpapi_max: Optional[int] = None, gemini_max: Optional[int] = None,
                 openrouter_max: Optional[int] = None):
        self.limits = {
            "serpapi": serpapi_max,
            "gemini": gemini_max,
            "openrouter": openrouter_max,
        }
        self.counts = {"serpapi": 0, "gemini": 0, "openrouter": 0}

    def can_consume(self, kind: str, n: int = 1) -> bool:
        limit = self.limits.get(kind)
        if limit is None or limit <= 0:
            return True
        return self.counts.get(kind, 0) + n <= limit

    def consume(self, kind: str, n: int = 1) -> bool:
        if not self.can_consume(kind, n):
            return False
        self.counts[kind] = self.counts.get(kind, 0) + n
        return True


class SQLiteKVCache:
    def __init__(self, db_path: str, table_name: str, ttl_hours: int = 72):
        self.db_path = db_path
        self.table_name = table_name
        self.ttl_seconds = ttl_hours * 3600 if ttl_hours and ttl_hours > 0 else None
        self.conn = sqlite3.connect(self.db_path)
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        self.conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {self.table_name} (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                ts REAL NOT NULL
            )
            """
        )
        self.conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{self.table_name}_ts ON {self.table_name}(ts)")
        self.conn.commit()

    def _is_expired(self, ts: float) -> bool:
        if self.ttl_seconds is None:
            return False
        return (time.time() - ts) > self.ttl_seconds

    def get(self, key: str) -> Optional[Any]:
        try:
            row = self.conn.execute(
                f"SELECT value, ts FROM {self.table_name} WHERE key = ?",
                (key,),
            ).fetchone()
            if not row:
                return None
            value_raw, ts = row
            if self._is_expired(ts):
                self.conn.execute(f"DELETE FROM {self.table_name} WHERE key = ?", (key,))
                self.conn.commit()
                return None
            return json.loads(value_raw)
        except Exception:
            return None

    def set(self, key: str, value: Any) -> None:
        try:
            self.conn.execute(
                f"""
                INSERT INTO {self.table_name}(key, value, ts)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, ts = excluded.ts
                """,
                (key, json.dumps(value, ensure_ascii=False), time.time()),
            )
            self.conn.commit()
        except Exception:
            logging.exception("Failed to persist cache key: %s", key)


class MethodStateStore:
    def __init__(self, db_path: str, table_name: str = "method_state"):
        self.db_path = db_path
        self.table_name = table_name
        self.conn = sqlite3.connect(self.db_path)
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        self.conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {self.table_name} (
                method_id TEXT PRIMARY KEY,
                service TEXT NOT NULL,
                method TEXT NOT NULL,
                status TEXT NOT NULL,
                reason TEXT,
                updated_ts REAL NOT NULL
            )
            """
        )
        self.conn.execute(
            f"CREATE INDEX IF NOT EXISTS idx_{self.table_name}_status ON {self.table_name}(status)"
        )
        self.conn.commit()

    def get_status(self, method_id: str) -> Optional[str]:
        row = self.conn.execute(
            f"SELECT status FROM {self.table_name} WHERE method_id = ?",
            (method_id,),
        ).fetchone()
        return row[0] if row else None

    def set_status(self, method_id: str, service: str, method: str, status: str,
                   reason: Optional[str] = None) -> None:
        self.conn.execute(
            f"""
            INSERT INTO {self.table_name}(method_id, service, method, status, reason, updated_ts)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(method_id) DO UPDATE SET
                service = excluded.service,
                method = excluded.method,
                status = excluded.status,
                reason = excluded.reason,
                updated_ts = excluded.updated_ts
            """,
            (method_id, service, method, status, reason, time.time()),
        )
        self.conn.commit()


class GeminiDocRootFinder:
    def __init__(self, api_key: Optional[str] = None, model: str = "gemini-3-flash-preview",
                 budget: Optional[APIBudget] = None):
        if api_key is None:
            api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY not found")
        if genai is None or types is None:
            raise RuntimeError("google-genai is not available")

        self.api_key = api_key
        self.model = model
        self.client = genai.Client(api_key=api_key)
        self.grounding_tool = types.Tool(google_search=types.GoogleSearch())
        self.config = types.GenerateContentConfig(tools=[self.grounding_tool])
        self.domain_cache: Dict[str, str] = {}
        self.budget = budget

    def generate_doc_root_query(self, service_name: str) -> str:
        return (
            f"Find the official API documentation root URL for {service_name}. "
            "Return only the root URL (developer docs home). "
            "If not found, answer 'No'."
        )

    def extract_urls_from_response(self, response) -> List[str]:
        all_urls: List[str] = []

        if hasattr(response, "candidates") and response.candidates:
            candidate = response.candidates[0]
            if hasattr(candidate, "grounding_metadata"):
                gm = candidate.grounding_metadata
                if hasattr(gm, "grounding_chunks") and gm.grounding_chunks:
                    for chunk in gm.grounding_chunks:
                        if hasattr(chunk, "web") and chunk.web and hasattr(chunk.web, "uri"):
                            all_urls.append(chunk.web.uri)

        if hasattr(response, "text") and response.text:
            url_pattern = r"https?://[^\s<>\"{}|\\^`\[\]()]+"
            text_urls = re.findall(url_pattern, response.text)
            for url in text_urls:
                url = url.rstrip(".,;:!?)'\"`*").rstrip("*")
                if url:
                    all_urls.append(url)

        seen = set()
        unique_urls = []
        for url in all_urls:
            if url not in seen:
                seen.add(url)
                unique_urls.append(url)
        return unique_urls

    def score_doc_root_url(self, url: str, service_name: str) -> int:
        url_lower = url.lower()
        service_lower = normalize_service_name(service_name)
        score = 0

        if any(domain in url_lower for domain in ["google.com", "vertexaisearch.cloud.google.com"]):
            return -100

        if any(pattern in url_lower for pattern in ["developers.", "developer.", "dev.", "docs.", "api."]):
            score += 20

        if service_lower and service_lower in url_lower.replace("-", "").replace("_", ""):
            score += 15

        if any(path in url_lower for path in ["/api", "/docs", "/documentation", "/reference"]):
            score += 10

        path_depth = url.count("/") - 2
        if path_depth > 2:
            score -= 5

        if "github.com" in url_lower and "github.io" not in url_lower:
            score -= 10

        if url.startswith("https://"):
            score += 5

        return score

    def find_best_doc_root_url(self, urls: List[str], service_name: str) -> Optional[str]:
        if not urls:
            return None

        scored: List[Tuple[int, str]] = []
        for url in urls:
            score = self.score_doc_root_url(url, service_name)
            if score > -50:
                scored.append((score, url))

        if not scored:
            return None

        scored.sort(reverse=True, key=lambda x: x[0])
        return scored[0][1]

    def search_doc_root_with_gemini(self, service_name: str) -> Optional[str]:
        cache_key = normalize_service_name(service_name)
        if cache_key in self.domain_cache:
            return self.domain_cache[cache_key]

        if self.budget and not self.budget.consume("gemini", 1):
            logging.warning("Gemini budget exceeded. Skipping %s", service_name)
            return None

        query = self.generate_doc_root_query(service_name)

        try:
            logging.info("[Gemini] Searching doc root for: %s", service_name)
            response = self.client.models.generate_content(
                model=self.model,
                contents=query,
                config=self.config,
            )

            if hasattr(response, "text") and response.text:
                text_response = response.text.strip().lower()
                if text_response in ["no", "no.", "нет"]:
                    return None

            urls = self.extract_urls_from_response(response)
            if not urls:
                return None

            best_url = self.find_best_doc_root_url(urls, service_name)
            if best_url:
                self.domain_cache[cache_key] = best_url
            return best_url

        except Exception as e:
            logging.error("Gemini error for %s: %s", service_name, e)
            return None


class SerpAPIMethodFinder:
    def __init__(self, serpapi_key: Optional[str] = None, limits: Optional[Limits] = None,
                 budget: Optional[APIBudget] = None, cache: Optional[SQLiteKVCache] = None,
                 state_store: Optional[MethodStateStore] = None):
        if serpapi_key is None:
            serpapi_key = os.getenv("SERPAPI_KEY")
        if not serpapi_key:
            raise ValueError("SERPAPI_KEY not found")

        self.serpapi_key = serpapi_key
        self.base_url = "https://serpapi.com/search"
        self.limits = limits or Limits.from_env()
        self.budget = budget
        self.cache = cache
        self.state_store = state_store

        self.total_queries_made = 0
        self.total_cache_hits = 0

    def load_methods_from_file(self, file_path: str) -> List[dict]:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logging.error("Failed to load methods file %s: %s", file_path, e)
            return []

    def load_doc_roots_from_file(self, file_path: str) -> Dict[str, Dict[str, str]]:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                doc_roots = json.load(f)

            result: Dict[str, Dict[str, str]] = {}
            if isinstance(doc_roots, dict):
                for service, url in doc_roots.items():
                    result[normalize_service_name(service)] = {
                        "service": service,
                        "doc_root_url": url,
                        "source": "unknown",
                    }
            elif isinstance(doc_roots, list):
                for item in doc_roots:
                    service = item.get("service", "")
                    url = item.get("doc_root_url", "")
                    source = item.get("source", "unknown")
                    if service and url:
                        result[normalize_service_name(service)] = {
                            "service": service,
                            "doc_root_url": url,
                            "source": source,
                        }
            return result
        except Exception as e:
            logging.error("Failed to load doc roots %s: %s", file_path, e)
            return {}

    def _build_site_target(self, root_url: str) -> str:
        raw = (root_url or "").strip()
        if not raw:
            return ""
        normalized = normalize_url_like(raw)
        candidate = normalized or raw
        try:
            parsed = urlparse(candidate)
            if parsed.netloc:
                return parsed.netloc
        except Exception:
            pass
        candidate = re.sub(r"^https?://", "", candidate, flags=re.IGNORECASE)
        return candidate.split("/", 1)[0].strip()

    def _build_queries(self, method_name: str, service_name: str, root_url: str,
                       method_link: Optional[str]) -> List[str]:
        queries: List[str] = []

        def _add(q: str) -> None:
            if q not in queries:
                queries.append(q)

        site_target = self._build_site_target(root_url)
        if not site_target:
            return []

        clean_method = re.sub(r"[^\w\s]", "", method_name or "").strip()
        service_clean = re.sub(r"[^\w\s]", "", service_name or "").strip()
        method_phrase = clean_method or (method_name or "").strip()

        if method_phrase:
            # Main query pattern requested by user.
            _add(f"site:{site_target} \"{method_phrase}\" endpoint")
            _add(f"site:{site_target} \"{method_phrase}\" API")

        path_terms = extract_path_terms(method_link or "")
        if path_terms:
            last_seg = path_terms[-1]
            _add(f"site:{site_target} \"{last_seg}\" endpoint")

        if service_clean and clean_method and service_clean.lower() not in clean_method.lower():
            _add(f"site:{site_target} \"{clean_method}\" \"{service_clean}\" endpoint")

        return queries[: self.limits.serpapi_max_queries_per_method]

    def _query_cache_key(self, query: str) -> str:
        norm_query = re.sub(r"\s+", " ", (query or "").strip().lower())
        return f"serpapi_query::{norm_query}"

    def _make_serpapi_request(self, query: str, method_name: str, service_name: str) -> Optional[dict]:
        if self.cache:
            cached = self.cache.get(self._query_cache_key(query))
            if isinstance(cached, dict) and isinstance(cached.get("links"), list):
                self.total_cache_hits += 1
                links = cached.get("links", [])
                return {
                    "service": service_name,
                    "method": method_name,
                    "query": query,
                    "links": links,
                    "total_results": len(links),
                    "source": "serpapi_cache",
                }

        if self.budget and not self.budget.consume("serpapi", 1):
            logging.warning("SerpAPI budget exceeded. Skipping query: %s", query)
            return None

        if self.total_queries_made >= self.limits.serpapi_max_queries_total:
            logging.warning("SerpAPI total query limit reached. Skipping query: %s", query)
            return None

        params = {
            "q": query,
            "api_key": self.serpapi_key,
            "engine": "google",
            "num": self.limits.serpapi_num_results,
            "hl": "en",
            "gl": "us",
        }

        for attempt in range(self.limits.serpapi_max_retries):
            try:
                logging.info("[SerpAPI] %s | %s", service_name, query)
                response = requests.get(self.base_url, params=params, timeout=30)
                response.raise_for_status()
                data = response.json()

                organic_results = data.get("organic_results", [])
                links = []
                for result in organic_results:
                    links.append({
                        "title": result.get("title", ""),
                        "link": result.get("link", ""),
                        "snippet": result.get("snippet", ""),
                        "position": result.get("position", 0),
                    })

                result_data = {
                    "service": service_name,
                    "method": method_name,
                    "query": query,
                    "links": links,
                    "total_results": len(links),
                    "source": "serpapi",
                }

                self.total_queries_made += 1
                if self.cache:
                    self.cache.set(
                        self._query_cache_key(query),
                        {"links": links, "fetched_at": time.time()},
                    )

                return result_data

            except requests.exceptions.RequestException as e:
                logging.error("SerpAPI request failed (%s): %s", service_name, e)
                if attempt < self.limits.serpapi_max_retries - 1:
                    time.sleep(2 ** attempt)
                else:
                    return None
            except Exception as e:
                logging.error("SerpAPI unexpected error (%s): %s", service_name, e)
                return None

        return None

    def search_method_with_serpapi(self, method_name: str, service_name: str, root_url: str,
                                   method_link: Optional[str]) -> Optional[dict]:
        queries = self._build_queries(method_name, service_name, root_url, method_link)
        result = None
        for idx, query in enumerate(queries, 1):
            result = self._make_serpapi_request(query, method_name, service_name)
            if result and result.get("links"):
                return result
            if idx < len(queries):
                time.sleep(self.limits.serpapi_request_delay)
        return result

    def score_method_link(self, link_data: dict, method_name: str, service_name: str,
                          method_link: Optional[str]) -> int:
        title = (link_data.get("title", "") or "").lower()
        url = (link_data.get("link", "") or "").lower()
        snippet = (link_data.get("snippet", "") or "").lower()

        method_lower = (method_name or "").lower()
        service_lower = (service_name or "").lower()

        score = 0

        if method_lower and method_lower in title:
            score += 25
        if method_lower and method_lower in url:
            score += 20
        if method_lower and method_lower in snippet:
            score += 12

        if any(path in url for path in ["/api/", "/docs/", "/reference/", "/documentation/"]):
            score += 12

        position = link_data.get("position", 10)
        score += max(0, 12 - position)

        method_tokens = [
            t for t in re.split(r"[^a-z0-9]+", method_lower)
            if len(t) >= 3 and t not in {"api", "http", "json", "rest", "list", "get", "set"}
        ]
        for token in method_tokens:
            if re.search(rf"(^|[/._-]){re.escape(token)}([/._-]|$)", url):
                score += 7
            elif token in url:
                score += 3
            if token in title:
                score += 4
            if token in snippet:
                score += 2
            if "#" in url and token in url.split("#", 1)[-1]:
                score += 6

        if any(word in title for word in ["overview", "getting started", "introduction"]):
            score -= 5
        if any(
            bad in url for bad in [
                "/blog/", "/news/", "/changelog", "release-note", "release-notes",
                "stackoverflow.com", "medium.com",
            ]
        ):
            score -= 20
        if any(cat in url for cat in ["/category/", "/categories/", "/section/", "/sections/", "/topic/", "/topics/"]):
            score -= 12

        if "#" in url:
            score += 3

        is_graphql_context = any("graphql" in s for s in [title, url, snippet, method_lower])
        if is_graphql_context:
            score += 6
            if any(word in method_lower for word in ["query", "mutation", "subscription"]):
                score += 4

        path_terms = extract_path_terms(method_link or "")
        if path_terms:
            for term in path_terms[:4]:
                if term and term.lower() in url:
                    score += 8
                if term and term.lower() in title:
                    score += 4

        fragment_terms = extract_fragment_terms(method_link or "")
        for term in fragment_terms[:4]:
            t = term.lower()
            if f"#{t}" in url or t in url.split("#", 1)[-1]:
                score += 8
            elif t in url:
                score += 3
            if t in title:
                score += 3

        if service_lower and service_lower in title:
            score += 4
        if service_lower and service_lower in url:
            score += 4

        return score

    def find_best_method_link(self, search_result: dict, method_link: Optional[str]) -> Optional[dict]:
        if not search_result or not search_result.get("links"):
            return None

        method_name = search_result["method"]
        service_name = search_result["service"]
        links = search_result["links"]

        scored_links = []
        for link_data in links:
            score = self.score_method_link(link_data, method_name, service_name, method_link)
            scored_links.append((score, link_data))

        scored_links.sort(reverse=True, key=lambda x: x[0])
        if scored_links:
            best_score, best_link = scored_links[0]
            return {
                "service": service_name,
                "method": method_name,
                "best_link": best_link,
                "score": best_score,
                "all_links": links,
                "source": "serpapi_filtered",
                "query": search_result.get("query"),
            }

        return None

    def process_methods_with_doc_roots(self, methods_file: str, doc_roots_file: str,
                                       output_file: str = "serpapi_method_results.json",
                                       max_methods: int = 0, resume: bool = True) -> List[dict]:
        methods = self.load_methods_from_file(methods_file)
        doc_roots = self.load_doc_roots_from_file(doc_roots_file)

        if not methods:
            logging.error("No methods loaded")
            return []
        if not doc_roots:
            logging.error("No doc roots loaded")
            return []

        results_map: Dict[str, dict] = {}
        failed_map: Dict[str, dict] = {}
        skipped_existing = 0

        if max_methods and max_methods > 0:
            methods = methods[:max_methods]

        if resume and os.path.exists(output_file):
            try:
                with open(output_file, "r", encoding="utf-8") as f:
                    existing_output = json.load(f)
                for item in existing_output.get("results", []):
                    method_id = item.get("method_id") or build_method_id(
                        item.get("service", ""),
                        item.get("method", ""),
                        item.get("method_link", ""),
                    )
                    item["method_id"] = method_id
                    results_map[method_id] = item
                for item in existing_output.get("failed_methods", []):
                    method_id = item.get("method_id") or build_method_id(
                        item.get("service", ""),
                        item.get("method", ""),
                        item.get("method_link", ""),
                    )
                    item["method_id"] = method_id
                    failed_map[method_id] = item
            except Exception as e:
                logging.warning("Failed to load existing output for resume: %s", e)

        def _persist_progress() -> None:
            results = list(results_map.values())
            failed_methods = list(failed_map.values())
            processed_count = len(results) + len(failed_methods)
            output_data = {
                "summary": {
                    "total_methods": len(methods),
                    "processed_methods": processed_count,
                    "skipped_existing": skipped_existing,
                    "found_methods": len(results),
                    "failed_methods": len(failed_methods),
                    "success_rate": len(results) / processed_count * 100 if processed_count > 0 else 0,
                    "serpapi_queries_made": self.total_queries_made,
                    "serpapi_cache_hits": self.total_cache_hits,
                },
                "results": results,
                "failed_methods": failed_methods,
            }
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(output_data, f, ensure_ascii=False, indent=2)

        for i, method_data in enumerate(methods, 1):
            service_name = method_data.get("name", "")
            method_name = method_data.get("method", "")
            method_link = method_data.get("method_link", "")

            if not service_name or not method_name:
                continue

            method_id = build_method_id(service_name, method_name, method_link)

            if resume and method_id in results_map:
                skipped_existing += 1
                continue

            if self.state_store:
                status = self.state_store.get_status(method_id)
                if resume and status == "done":
                    skipped_existing += 1
                    continue
                self.state_store.set_status(method_id, service_name, method_name, "searching")

            service_key = normalize_service_name(service_name)
            doc_root_entry = doc_roots.get(service_key)

            if not doc_root_entry:
                failed_map[method_id] = {
                    "method_id": method_id,
                    "service": service_name,
                    "method": method_name,
                    "method_link": method_link,
                    "reason": "no_doc_root",
                }
                if self.state_store:
                    self.state_store.set_status(method_id, service_name, method_name, "failed_final", "no_doc_root")
                _persist_progress()
                continue

            doc_root_url = doc_root_entry.get("doc_root_url", "")
            domain = extract_domain_from_url(doc_root_url)
            if not domain:
                failed_map[method_id] = {
                    "method_id": method_id,
                    "service": service_name,
                    "method": method_name,
                    "method_link": method_link,
                    "reason": "invalid_doc_root",
                }
                if self.state_store:
                    self.state_store.set_status(method_id, service_name, method_name, "failed_final", "invalid_doc_root")
                _persist_progress()
                continue

            logging.info("[%d/%d] %s | %s", i, len(methods), service_name, method_name)

            search_result = self.search_method_with_serpapi(method_name, service_name, doc_root_url, method_link)
            if search_result and search_result.get("links"):
                best_result = self.find_best_method_link(search_result, method_link)
                if best_result:
                    best_result["method_id"] = method_id
                    best_result["doc_root_url"] = doc_root_url
                    best_result["doc_root_source"] = doc_root_entry.get("source", "unknown")
                    best_result["method_link"] = method_link
                    results_map[method_id] = best_result
                    failed_map.pop(method_id, None)
                    if self.state_store:
                        self.state_store.set_status(method_id, service_name, method_name, "done")
                else:
                    failed_map[method_id] = {
                        "method_id": method_id,
                        "service": service_name,
                        "method": method_name,
                        "method_link": method_link,
                        "reason": "no_relevant_links",
                    }
                    if self.state_store:
                        self.state_store.set_status(method_id, service_name, method_name, "failed_retryable", "no_relevant_links")
            else:
                failed_map[method_id] = {
                    "method_id": method_id,
                    "service": service_name,
                    "method": method_name,
                    "method_link": method_link,
                    "reason": "no_search_results",
                }
                if self.state_store:
                    self.state_store.set_status(method_id, service_name, method_name, "failed_retryable", "no_search_results")

            _persist_progress()
            if i < len(methods):
                time.sleep(self.limits.serpapi_request_delay)

        _persist_progress()
        return list(results_map.values())


class OpenRouterLinkValidator:
    def __init__(self, openrouter_api_key: Optional[str] = None, model: str = "google/gemini-3-flash-preview",
                 limits: Optional[Limits] = None, budget: Optional[APIBudget] = None,
                 cache: Optional[SQLiteKVCache] = None):
        if openrouter_api_key is None:
            openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
        if not openrouter_api_key:
            raise ValueError("OPENROUTER_API_KEY not found")

        self.openrouter_api_key = openrouter_api_key
        self.openrouter_base_url = "https://openrouter.ai/api/v1"
        self.model = model
        self.limits = limits or Limits.from_env()
        self.budget = budget
        self.cache = cache

        self.request_timeout = 30
        self.max_retries = 2

        self.web_headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        }

    def load_search_results(self, file_path: str) -> dict:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logging.error("Failed to load search results %s: %s", file_path, e)
            return {}

    def _looks_like_js_shell(self, html_content: str) -> bool:
        if not html_content:
            return True
        html_lower = html_content.lower()
        if len(html_content) < 1200:
            return True
        shell_markers = [
            "id=\"root\"",
            "id=\"app\"",
            "__next",
            "window.__",
            "swagger-ui",
            "redoc",
            "docusaurus",
            "react",
            "vue",
            "angular",
        ]
        has_shell_marker = any(m in html_lower for m in shell_markers)
        text_len = 0
        if BeautifulSoup:
            try:
                soup = BeautifulSoup(html_content, "html.parser")
                for element in soup(["script", "style", "noscript", "meta", "link"]):
                    element.decompose()
                text_len = len(soup.get_text(separator=" ", strip=True))
            except Exception:
                text_len = 0
        else:
            cleaned = re.sub(r"<script[\s\S]*?</script>", " ", html_content, flags=re.IGNORECASE)
            cleaned = re.sub(r"<style[\s\S]*?</style>", " ", cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r"<[^>]+>", " ", cleaned)
            text_len = len(re.sub(r"\s+", " ", cleaned).strip())

        return has_shell_marker and text_len < 800

    def _fetch_via_jina_reader(self, url: str) -> Optional[str]:
        reader_url = f"https://r.jina.ai/{url}"
        try:
            response = requests.get(reader_url, headers=self.web_headers, timeout=self.request_timeout + 15, allow_redirects=True)
            response.raise_for_status()
            text = response.text or ""
            # Jina can return short error pages; keep only meaningful bodies.
            if len(text.strip()) < 400:
                return None
            return text
        except requests.exceptions.RequestException:
            return None

    def fetch_webpage_content(self, url: str) -> Optional[str]:
        for attempt in range(self.max_retries):
            try:
                response = requests.get(url, headers=self.web_headers, timeout=self.request_timeout, allow_redirects=True)
                response.raise_for_status()

                content_type = response.headers.get("content-type", "").lower()
                if "text/html" not in content_type:
                    return None

                html_text = response.text
                if self._looks_like_js_shell(html_text):
                    fallback = self._fetch_via_jina_reader(url)
                    if fallback:
                        return fallback
                return html_text

            except requests.exceptions.RequestException as e:
                logging.error("Fetch error (%d): %s", attempt + 1, e)
                if attempt < self.max_retries - 1:
                    time.sleep(2 ** attempt)
                else:
                    return None

        return None

    def clean_html_content(self, html_content: str, method_name: str = "", method_link: Optional[str] = None,
                           page_url: str = "") -> Optional[str]:
        try:
            if BeautifulSoup:
                soup = BeautifulSoup(html_content, "html.parser")
                for element in soup(["script", "style", "nav", "header", "footer", "aside", "iframe", "noscript", "meta", "link"]):
                    element.decompose()

                main_content = None
                for selector in ["main", "article", ".content", ".documentation", ".docs", "#content", ".main-content", ".api-docs"]:
                    main_content = soup.select_one(selector)
                    if main_content:
                        break

                if not main_content:
                    main_content = soup.find("body") or soup

                # Keep link semantics for list/category pages so the validator can
                # distinguish "method listed here" from "method documented here".
                for anchor in main_content.find_all("a", href=True):
                    link_text = anchor.get_text(separator=" ", strip=True)
                    href = (anchor.get("href") or "").strip()
                    if not href:
                        continue
                    href_low = href.lower()
                    if href_low.startswith(("javascript:", "mailto:", "tel:", "#")):
                        if link_text:
                            anchor.replace_with(f" {link_text} ")
                        else:
                            anchor.decompose()
                        continue
                    resolved = urljoin(page_url, href) if page_url else href
                    if link_text:
                        anchor.replace_with(f" {link_text} (LINK: {resolved}) ")
                    else:
                        anchor.replace_with(f" (LINK: {resolved}) ")

                text = main_content.get_text(separator=" ", strip=True)
            else:
                text = re.sub(r"<[^>]+>", " ", html_content)

            text = re.sub(r"\s+", " ", text)
            if len(text) > self.limits.openrouter_max_content_chars:
                limit = self.limits.openrouter_max_content_chars
                text_lower = text.lower()
                candidate_terms: List[str] = []

                method_tokens = [
                    t for t in re.split(r"[^a-z0-9]+", (method_name or "").lower())
                    if len(t) >= 3 and t not in {"api", "http", "json", "rest"}
                ]
                candidate_terms.extend(method_tokens[:8])
                candidate_terms.extend([t.lower() for t in extract_path_terms(method_link or "")[:6]])
                candidate_terms.extend([t.lower() for t in extract_fragment_terms(method_link or "")[:6]])

                first_idx = -1
                for term in candidate_terms:
                    idx = text_lower.find(term)
                    if idx >= 0 and (first_idx < 0 or idx < first_idx):
                        first_idx = idx

                if first_idx >= 0:
                    start = max(0, first_idx - (limit // 3))
                    end = min(len(text), start + limit)
                    start = max(0, end - limit)
                    focused = text[start:end]
                    if start > 0:
                        focused = "... " + focused
                    if end < len(text):
                        focused = focused + " ..."
                    text = focused
                else:
                    text = text[:limit] + "..."

            return text
        except Exception as e:
            logging.error("HTML clean error: %s", e)
            return None

    def generate_validation_prompt(self, method_name: str, service_name: str, page_content: str, page_url: str) -> str:
        return (
            "You are a strict API docs validator. "
            "Task: decide if THIS exact page URL directly documents the requested API method. "
            "If method is only listed in a category/index/list page (for example as '(LINK: ...)'), answer NO. "
            "If this exact page is a direct method documentation page, answer YES. "
            "Reply with exactly one token: YES or NO. "
            "No JSON. No explanation. No extra text.\n"
            f"Service: {service_name}\n"
            f"Method: {method_name}\n"
            f"URL: {page_url}\n"
            f"Content: {page_content}\n"
        )

    def _extract_yes_no(self, text: str) -> Optional[str]:
        if not text:
            return None
        text_upper = text.strip().upper()
        if text_upper == "YES":
            return "yes"
        if text_upper == "NO":
            return "no"

        yn = re.findall(r"\b(YES|NO)\b", text_upper)
        if not yn:
            return None
        return "yes" if yn[0] == "YES" else "no"

    def validate_with_llm(self, method_name: str, service_name: str, page_content: str, page_url: str) -> Optional[str]:
        if self.budget and not self.budget.consume("openrouter", 1):
            logging.warning("OpenRouter budget exceeded. Skipping %s", method_name)
            return None

        prompt = self.generate_validation_prompt(method_name, service_name, page_content, page_url)

        headers = {
            "Authorization": f"Bearer {self.openrouter_api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "max_tokens": self.limits.openrouter_max_tokens,
        }

        for attempt in range(self.max_retries):
            try:
                response = requests.post(
                    f"{self.openrouter_base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=self.request_timeout,
                )
                response.raise_for_status()

                data = response.json()
                if "choices" in data and data["choices"]:
                    content = data["choices"][0]["message"]["content"]
                    return self._extract_yes_no(content)

                return None

            except requests.exceptions.RequestException as e:
                logging.error("OpenRouter request failed (%d): %s", attempt + 1, e)
                if attempt < self.max_retries - 1:
                    time.sleep(2 ** attempt)
                else:
                    return None
            except Exception as e:
                logging.error("OpenRouter unexpected error: %s", e)
                return None

        return None

    def validate_single_result(self, result: dict) -> dict:
        service = result.get("service", "")
        method = result.get("method", "")
        method_id = result.get("method_id") or build_method_id(service, method, result.get("method_link", ""))
        best_link = result.get("best_link", {})
        url = best_link.get("link", "")
        validation_cache_key = f"validation::v5::{method_id}::{url}::{self.model}"

        if self.cache:
            cached_validation = self.cache.get(validation_cache_key)
            if isinstance(cached_validation, str) and cached_validation in {"yes", "no"}:
                return {
                    "service": service,
                    "method": method,
                    "url": url,
                    "validation_status": "success",
                    "validation_result": cached_validation,
                    "validation_yes_no": cached_validation,
                    "original_score": result.get("score", 0),
                    "error": None,
                    "source": "validation_cache",
                }

        if not url:
            return {
                "service": service,
                "method": method,
                "url": url,
                "validation_status": "no_url",
                "validation_result": None,
                "error": "URL not found",
            }

        html_content = self.fetch_webpage_content(url)
        if not html_content:
            return {
                "service": service,
                "method": method,
                "url": url,
                "validation_status": "fetch_failed",
                "validation_result": None,
                "error": "fetch_failed",
            }

        clean_content = self.clean_html_content(
            html_content,
            method_name=method,
            method_link=result.get("method_link", ""),
            page_url=url,
        )
        if not clean_content:
            return {
                "service": service,
                "method": method,
                "url": url,
                "validation_status": "clean_failed",
                "validation_result": None,
                "error": "clean_failed",
            }

        validation_result = self.validate_with_llm(method, service, clean_content, url)
        if validation_result not in {"yes", "no"}:
            return {
                "service": service,
                "method": method,
                "url": url,
                "validation_status": "llm_failed",
                "validation_result": None,
                "error": "llm_failed",
            }

        if self.cache:
            self.cache.set(validation_cache_key, validation_result)

        return {
            "service": service,
            "method": method,
            "url": url,
            "validation_status": "success",
            "validation_result": validation_result,
            "validation_yes_no": validation_result,
            "original_score": result.get("score", 0),
            "error": None,
        }

    def validate_search_results(self, input_file: str, output_file: str = "validated_results.json",
                                min_score: int = 0, max_items: int = 0) -> List[dict]:
        search_data = self.load_search_results(input_file)
        if not search_data:
            logging.error("No search data")
            return []

        results = search_data.get("results", [])
        if not results:
            logging.error("No results to validate")
            return []

        if min_score > 0:
            results = [r for r in results if r.get("score", 0) >= min_score]

        if max_items and max_items > 0:
            results = results[:max_items]

        validated_results: List[dict] = []
        for i, result in enumerate(results, 1):
            logging.info("[Validation %d/%d] %s | %s", i, len(results), result.get("service"), result.get("method"))
            validated_results.append(self.validate_single_result(result))
            if i < len(results):
                time.sleep(self.limits.openrouter_request_delay)

        summary = {
            "total_results": len(results),
            "successful_validations": len([r for r in validated_results if r.get("validation_status") == "success"]),
            "validation_success_rate": len([r for r in validated_results if r.get("validation_status") == "success"]) / len(results) * 100 if results else 0,
            "processing_date": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

        output_data = {
            "summary": summary,
            "validated_results": validated_results,
            "original_search_summary": search_data.get("summary", {}),
        }

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)

        return validated_results


class CombinedAPIDocFinder:
    def __init__(self, gemini_api_key: Optional[str] = None, serpapi_key: Optional[str] = None,
                 limits: Optional[Limits] = None, budget: Optional[APIBudget] = None,
                 manual_doc_roots_file: str = "manual_doc_roots.json"):
        self.limits = limits or Limits.from_env()
        self.budget = budget

        self.gemini_api_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
        self.serpapi_key = serpapi_key or os.getenv("SERPAPI_KEY")

        self.gemini_finder: Optional[GeminiDocRootFinder] = None
        if self.gemini_api_key:
            try:
                self.gemini_finder = GeminiDocRootFinder(self.gemini_api_key, budget=self.budget)
            except Exception as e:
                logging.warning("Gemini unavailable: %s", e)

        if not self.serpapi_key:
            raise ValueError("SERPAPI_KEY required")

        sqlite_db_path = os.getenv("API_FINDER_DB_PATH", "ultimate_api_doc_finder.sqlite3")
        cache = SQLiteKVCache(
            db_path=sqlite_db_path,
            table_name="serpapi_query_cache",
            ttl_hours=self.limits.serpapi_cache_ttl_hours,
        )
        state_store = MethodStateStore(
            db_path=sqlite_db_path,
            table_name="method_state",
        )
        self.serpapi_finder = SerpAPIMethodFinder(
            self.serpapi_key,
            limits=self.limits,
            budget=self.budget,
            cache=cache,
            state_store=state_store,
        )

        self.known_doc_roots = {
            "Todoist": "https://developer.todoist.com",
            "HubSpot": "https://developers.hubspot.com",
            "Slack": "https://api.slack.com",
            "Stripe": "https://docs.stripe.com",
            "GitHub": "https://docs.github.com",
            "Twilio": "https://www.twilio.com/docs",
            "Zoom": "https://developers.zoom.us",
            "Bitly": "https://dev.bitly.com",
            "Mailchimp": "https://mailchimp.com/developer",
            "Shopify": "https://shopify.dev",
            "Airtable": "https://airtable.com/developers",
            "Notion": "https://developers.notion.com",
            "Trello": "https://developer.atlassian.com/cloud/trello",
            "Asana": "https://developers.asana.com",
            "Discord": "https://discord.com/developers/docs",
            "Telegram": "https://core.telegram.org/bots/api",
            "WhatsApp": "https://developers.facebook.com/docs/whatsapp",
            "Instagram": "https://developers.facebook.com/docs/instagram-api",
            "Facebook": "https://developers.facebook.com/docs",
            "Twitter": "https://developer.twitter.com/en/docs",
            "LinkedIn": "https://learn.microsoft.com/en-us/linkedin",
            "YouTube": "https://developers.google.com/youtube",
            "Google Drive": "https://developers.google.com/drive",
            "Google Calendar": "https://developers.google.com/calendar",
            "Dropbox": "https://www.dropbox.com/developers",
            "OneDrive": "https://learn.microsoft.com/en-us/onedrive/developer",
            "PayPal": "https://developer.paypal.com/docs",
            "Square": "https://developer.squareup.com",
            "Salesforce": "https://developer.salesforce.com/docs",
            "Zendesk": "https://developer.zendesk.com/api-reference",
            "Intercom": "https://developers.intercom.com",
            "Freshworks": "https://developers.freshworks.com",
            "Pipedrive": "https://developers.pipedrive.com",
            "Monday.com": "https://developer.monday.com",
            "ClickUp": "https://clickup.com/api",
            "Basecamp": "https://github.com/basecamp/bc3-api",
            "Jira": "https://developer.atlassian.com/cloud/jira/platform/rest/v3",
            "Confluence": "https://developer.atlassian.com/cloud/confluence/rest/v2",
        }

        self.known_doc_roots_norm = {normalize_service_name(k): v for k, v in self.known_doc_roots.items()}
        self.manual_doc_roots_file = manual_doc_roots_file

    def load_methods_from_file(self, file_path: str) -> List[dict]:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logging.error("Failed to load methods %s: %s", file_path, e)
            return []

    def extract_unique_services(self, methods: List[dict]) -> List[str]:
        services = list(set([m.get("name", "").strip() for m in methods if m.get("name")]))
        services.sort()
        return services

    def load_manual_doc_roots(self) -> Dict[str, str]:
        if not os.path.exists(self.manual_doc_roots_file):
            return {}
        try:
            with open(self.manual_doc_roots_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            manual: Dict[str, str] = {}
            if isinstance(data, dict):
                for k, v in data.items():
                    if k and v:
                        manual[normalize_service_name(k)] = v
            elif isinstance(data, list):
                for item in data:
                    service = item.get("service") or item.get("name")
                    url = item.get("doc_root_url") or item.get("url")
                    if service and url:
                        manual[normalize_service_name(service)] = url
            return manual
        except Exception as e:
            logging.warning("Failed to load manual doc roots: %s", e)
            return {}

    def extract_doc_roots_from_methods(self, methods: List[dict]) -> Dict[str, str]:
        roots: Dict[str, str] = {}
        for m in methods:
            service = m.get("name", "")
            url = m.get("method_link", "")
            if not service or not url:
                continue
            url = normalize_url_like(url) or ""
            if not url:
                continue
            domain = extract_domain_from_url(url)
            if not domain:
                continue
            scheme = "https" if url.startswith("https://") else "http"
            root = f"{scheme}://{domain}"
            key = normalize_service_name(service)
            if key and key not in roots:
                roots[key] = root
        return roots

    def find_doc_roots_combined(self, methods: List[dict]) -> Dict[str, Dict[str, str]]:
        services = self.extract_unique_services(methods)
        doc_roots: Dict[str, Dict[str, str]] = {}

        manual = self.load_manual_doc_roots()
        method_link_roots = self.extract_doc_roots_from_methods(methods)

        for service in services:
            key = normalize_service_name(service)
            if key in manual:
                doc_roots[key] = {"service": service, "doc_root_url": manual[key], "source": "manual"}
                continue

            if key in self.known_doc_roots_norm:
                doc_roots[key] = {"service": service, "doc_root_url": self.known_doc_roots_norm[key], "source": "known"}
                continue

            if key in method_link_roots:
                doc_roots[key] = {"service": service, "doc_root_url": method_link_roots[key], "source": "method_link"}
                continue

            if self.gemini_finder:
                url = self.gemini_finder.search_doc_root_with_gemini(service)
                if url:
                    doc_roots[key] = {"service": service, "doc_root_url": url, "source": "gemini"}

        return doc_roots

    def save_doc_roots(self, doc_roots: Dict[str, Dict[str, str]], output_file: str) -> None:
        doc_roots_list = []
        for _, entry in doc_roots.items():
            doc_roots_list.append({
                "service": entry.get("service"),
                "doc_root_url": entry.get("doc_root_url"),
                "type": "documentation_root",
                "source": entry.get("source", "combined"),
                "description": f"Doc root for {entry.get('service')}",
            })
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(doc_roots_list, f, ensure_ascii=False, indent=2)

    def process_methods_file(self, methods_file: str,
                             doc_roots_output: str = "combined_doc_roots.json",
                             methods_output: str = "combined_method_results.json",
                             resume: bool = True) -> Optional[List[dict]]:
        methods = self.load_methods_from_file(methods_file)
        if not methods:
            return None

        doc_roots = self.find_doc_roots_combined(methods)
        if not doc_roots:
            return None

        self.save_doc_roots(doc_roots, doc_roots_output)

        available_services = set(doc_roots.keys())
        filtered_methods = [m for m in methods if normalize_service_name(m.get("name", "")) in available_services]

        if not filtered_methods:
            return None

        temp_methods_file = f"temp_filtered_methods_{int(time.time())}.json"
        with open(temp_methods_file, "w", encoding="utf-8") as f:
            json.dump(filtered_methods, f, ensure_ascii=False, indent=2)

        results = self.serpapi_finder.process_methods_with_doc_roots(
            methods_file=temp_methods_file,
            doc_roots_file=doc_roots_output,
            output_file=methods_output,
            max_methods=self.limits.max_methods,
            resume=resume,
        )

        try:
            os.remove(temp_methods_file)
        except Exception:
            pass

        return results


class UltimateAPIDocFinder:
    def __init__(self, gemini_api_key: Optional[str] = None, serpapi_key: Optional[str] = None,
                 openrouter_api_key: Optional[str] = None, limits: Optional[Limits] = None):
        self.limits = limits or Limits.from_env()
        self.sqlite_db_path = os.getenv("API_FINDER_DB_PATH", "ultimate_api_doc_finder.sqlite3")
        self.budget = APIBudget(
            serpapi_max=self.limits.serpapi_max_queries_total,
            gemini_max=self.limits.gemini_max_requests,
            openrouter_max=self.limits.openrouter_max_requests,
        )

        self.gemini_api_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
        self.serpapi_key = serpapi_key or os.getenv("SERPAPI_KEY")
        self.openrouter_api_key = openrouter_api_key or os.getenv("OPENROUTER_API_KEY")

        if not self.serpapi_key:
            raise ValueError("SERPAPI_KEY required")

        self.combined_finder = CombinedAPIDocFinder(
            gemini_api_key=self.gemini_api_key,
            serpapi_key=self.serpapi_key,
            limits=self.limits,
            budget=self.budget,
        )

        self.validator: Optional[OpenRouterLinkValidator] = None
        if self.openrouter_api_key:
            try:
                validation_cache = SQLiteKVCache(
                    db_path=self.sqlite_db_path,
                    table_name="validation_cache",
                    ttl_hours=24 * 30,
                )
                self.validator = OpenRouterLinkValidator(
                    self.openrouter_api_key,
                    limits=self.limits,
                    budget=self.budget,
                    cache=validation_cache,
                )
            except Exception as e:
                logging.warning("Validator init failed: %s", e)

    def process_methods_with_validation(self, methods_file: str,
                                        doc_roots_output: str = "ultimate_doc_roots.json",
                                        search_output: str = "ultimate_search_results.json",
                                        validation_output: str = "ultimate_validated_results.json",
                                        final_output: str = "ultimate_final_results.json",
                                        resume: bool = True) -> Optional[dict]:
        start_time = time.time()

        search_results = self.combined_finder.process_methods_file(
            methods_file=methods_file,
            doc_roots_output=doc_roots_output,
            methods_output=search_output,
            resume=resume,
        )

        if not search_results:
            logging.error("No search results")
            return None

        validated_results = None
        if self.validator:
            validated_results = self.validator.validate_search_results(
                input_file=search_output,
                output_file=validation_output,
                min_score=self.limits.min_score_to_validate,
            )

        final_report = self.create_final_report(search_results, validated_results, methods_file, start_time)

        with open(final_output, "w", encoding="utf-8") as f:
            json.dump(final_report, f, ensure_ascii=False, indent=2)

        return final_report

    def create_final_report(self, search_results: List[dict], validated_results: Optional[List[dict]],
                            input_file: str, start_time: float) -> dict:
        try:
            with open(input_file, "r", encoding="utf-8") as f:
                original_methods = json.load(f)
            total_methods = len(original_methods)
        except Exception:
            total_methods = 0

        found_by_search = len(search_results) if search_results else 0

        validated_by_llm = 0
        confirmed_by_llm = 0
        llm_yes_results: List[dict] = []
        llm_no_results: List[dict] = []

        if validated_results:
            validated_by_llm = len([r for r in validated_results if r.get("validation_status") == "success"])

            llm_yes_results = [
                r for r in validated_results
                if r.get("validation_status") == "success"
                and str(r.get("validation_result", "")).lower() == "yes"
            ]
            llm_no_results = [
                r for r in validated_results
                if r.get("validation_status") == "success"
                and str(r.get("validation_result", "")).lower() == "no"
            ]
            confirmed_by_llm = len(llm_yes_results)

        if validated_results:
            final_success_rate = (confirmed_by_llm / total_methods * 100) if total_methods > 0 else 0
        else:
            final_success_rate = (found_by_search / total_methods * 100) if total_methods > 0 else 0

        return {
            "metadata": {
                "input_file": input_file,
                "processing_date": time.strftime("%Y-%m-%d %H:%M:%S"),
                "total_processing_time": time.time() - start_time,
                "validation_enabled": validated_results is not None,
                "budget_usage": self.budget.counts,
            },
            "summary": {
                "total_methods": total_methods,
                "found_by_search": found_by_search,
                "search_success_rate": (found_by_search / total_methods * 100) if total_methods > 0 else 0,
                "validated_by_llm": validated_by_llm,
                "confirmed_by_llm": confirmed_by_llm,
                "llm_yes_count": len(llm_yes_results),
                "llm_no_count": len(llm_no_results),
                "final_success_rate": final_success_rate,
            },
            "search_results": search_results or [],
            "validated_results": validated_results or [],
            "llm_yes_results": llm_yes_results,
            "llm_no_results": llm_no_results,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Find API documentation links for methods")
    parser.add_argument("--methods-file", default="api_methods5.json")
    parser.add_argument("--doc-roots-output", default="ultimate_doc_roots.json")
    parser.add_argument("--search-output", default="ultimate_search_results2.json")
    parser.add_argument("--validation-output", default="ultimate_validated_results.json")
    parser.add_argument("--final-output", default="ultimate_final_report.json")
    parser.add_argument("--no-resume", action="store_true", help="Process all methods from scratch")
    parser.add_argument("--no-validation", action="store_true", help="Skip LLM validation stage")
    args = parser.parse_args()

    if not os.getenv("SERPAPI_KEY"):
        print("SERPAPI_KEY is required")
        return

    finder = UltimateAPIDocFinder(
        openrouter_api_key="" if args.no_validation else os.getenv("OPENROUTER_API_KEY"),
    )
    report = finder.process_methods_with_validation(
        methods_file=args.methods_file,
        doc_roots_output=args.doc_roots_output,
        search_output=args.search_output,
        validation_output=args.validation_output,
        final_output=args.final_output,
        resume=not args.no_resume,
    )

    if report:
        print("Done. Final success rate:", f"{report['summary']['final_success_rate']:.1f}%")


if __name__ == "__main__":
    main()
