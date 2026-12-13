"""Hybrid AI Engine for NotZeka: Gemini, OpenAI, Ollama, and Local Offline NLP."""

from __future__ import annotations

import json
import math
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from typing import Any


class AIProviderError(RuntimeError):
    """Raised when an external AI provider call fails."""


TURKISH_STOPWORDS = frozenset(
    {
        "acaba", "ama", "ancak", "artık", "aslında", "ayrıca", "az", "bana",
        "bazı", "belki", "ben", "beni", "benim", "beş", "bile", "bir", "birçok",
        "biri", "birkaç", "birşey", "biz", "bize", "bizi", "bizim", "bu", "buna",
        "bunda", "bundan", "bunlar", "bunu", "bunun", "burada", "böyle", "bütün",
        "çok", "çünkü", "da", "daha", "dahi", "de", "defa", "değil", "diğer",
        "diye", "dokuz", "dolayı", "dört", "elbette", "en", "etmek", "etti",
        "fakat", "falan", "filan", "gerek", "gibi", "göre", "halen", "hangi",
        "hani", "hatta", "hem", "henüz", "hep", "hepsi", "her", "herhangi",
        "herkes", "hiç", "hiçbir", "için", "içinde", "iki", "ile", "ilgili",
        "ise", "işte", "kadar", "karşı", "kendi", "kendini", "kez", "ki", "kim",
        "kime", "kimi", "kimse", "madem", "mı", "mi", "mu", "mü", "nasıl",
        "ne", "neden", "nedenle", "nerde", "nerede", "nereye", "niçin", "niye",
        "o", "olan", "olarak", "oldu", "olduğu", "olmak", "olsa", "olsun", "olup",
        "olur", "on", "ona", "ondan", "onlar", "onu", "onun", "orada", "oysa",
        "pek", "rağmen", "sadece", "sanki", "sekiz", "sen", "senden", "seni",
        "senin", "siz", "sizi", "sizin", "sonra", "şayet", "şey", "şimdi", "şöyle",
        "şu", "şuna", "şunda", "şundan", "şunlar", "şunu", "tabii", "tam",
        "tarafından", "tüm", "üç", "üzere", "var", "vardı", "ve", "veya", "ya",
        "yani", "yapılan", "yapmak", "yaptı", "yedi", "yerine", "yine", "yok",
        "yoksa", "zaten", "zira", "the", "and", "for", "with", "that", "this",
        "from", "are", "was", "were", "have", "has", "had", "not", "but", "can",
        "will", "just", "into", "about", "your", "our", "you", "they", "their",
    }
)

CUE_WORDS = frozenset(
    {
        "önemli", "karar", "sonuç", "hedef", "öncelik", "kritik", "özet",
        "sonraki", "plan", "bütçe", "tarih", "teslim", "sorumlu", "dikkat",
        "important", "decision", "result", "goal", "priority", "critical",
        "summary", "deadline", "key", "conclusion",
    }
)

TASK_PATTERNS = (
    r"\b\w+(?:meli|malı|meliyiz|malıyız|melisin|malısın|melidir|malıdır)\b",
    r"\b(?:yapılacak|tamamlanacak|hazırlanacak|gönderilecek|paylaşılacak|güncellenecek|incelenecek|kontrol\s+edilecek|test\s+edilecek)\b",
    r"\b(?:hazırla|tamamla|gönder|paylaş|güncelle|kontrol\s+et|test\s+et|incele|planla|oluştur|ara|yaz|düzelt|ekle|kur|doğrula)\b",
    r"\b(?:gerekiyor|gerekli|lazım|todo|to-do|action|must|should|need\s+to|follow\s+up)\b",
)

TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "toplantı": ("toplantı", "ekip", "karar", "gündem", "meeting", "sync"),
    "proje": ("proje", "sürüm", "teslim", "roadmap", "q1", "q2", "q3", "q4", "sprint"),
    "yazılım": ("python", "api", "sql", "sqlite", "backend", "frontend", "kod", "test", "bug", "indeksleme"),
    "tasarım": ("tasarım", "ui", "ux", "tema", "kart", "renk", "arayüz", "figma"),
    "yapay-zeka": ("yapay zeka", "ai", "llm", "prompt", "gemini", "openai", "ollama", "model"),
    "planlama": ("plan", "hedef", "hafta", "günlük", "rutin", "öncelik", "takvim"),
    "öğrenme": ("öğrenme", "okuma", "not", "ders", "eğitim", "araştırma", "rehber"),
    "ürün": ("ürün", "kullanıcı", "geri bildirim", "beta", "özellik", "müşteri"),
    "finans": ("bütçe", "maliyet", "fiyat", "ödeme", "fatura", "gelir", "gider"),
}


def turkish_lower(text: str) -> str:
    """Lowercase text with proper Turkish dotted/dotless I handling."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def turkish_capitalize(text: str) -> str:
    """Capitalize first letter safely for Turkish text."""
    if not text:
        return text
    first = text[0]
    upper_first = "İ" if first == "i" else ("I" if first == "ı" else first.upper())
    return upper_first + text[1:]


def _strip_markdown(text: str) -> str:
    """Strip common Markdown markers for cleaner sentence analysis."""
    cleaned = re.sub(r"```[\s\S]*?```", " ", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"^\s{0,3}#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*+]\s+\[[ xX]\]\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"[*_~>]+", "", cleaned)
    return cleaned


def _tokenize(text: str) -> list[str]:
    """Tokenize into meaningful Turkish/English words excluding stopwords."""
    words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9]{2,}", turkish_lower(text))
    return [w for w in words if w not in TURKISH_STOPWORDS and not w.isdigit()]


def _split_sentences(text: str) -> list[str]:
    """Split text into clean sentences while preserving logical order."""
    plain = _strip_markdown(text)
    lines = [line.strip() for line in plain.splitlines() if line.strip()]
    sentences: list[str] = []
    for line in lines:
        parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9])", line)
        for part in parts:
            s = re.sub(r"\s+", " ", part).strip()
            if len(s) >= 12:
                sentences.append(s)
    return sentences


def _jaccard_similarity(tokens_a: set[str], tokens_b: set[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def _extract_tasks_from_text(text: str) -> list[str]:
    """Extract candidate action items from plain or Markdown text."""
    candidates: list[str] = []
    seen_norm: set[str] = set()

    # 1. Explicit markdown checkboxes
    for match in re.finditer(r"^\s*[-*+]\s*\[[ ]\]\s+(.+)$", text, flags=re.MULTILINE):
        item = match.group(1).strip()
        norm = turkish_lower(item)
        if item and norm not in seen_norm:
            seen_norm.add(norm)
            candidates.append(item)

    # 2. Sentence / line level heuristic detection
    raw_segments = re.split(r"\n+|(?<=[.!?])\s+", _strip_markdown(text))
    for seg in raw_segments:
        line = re.sub(r"\s+", " ", seg).strip(" -•*\t")
        if len(line) < 8 or len(line) > 220:
            continue
        low = turkish_lower(line)
        if any(re.search(pat, low) for pat in TASK_PATTERNS):
            cleaned = re.sub(r"^(?:ayrıca|bir de|ek olarak|sonra|ve)\s+", "", line, flags=re.IGNORECASE)
            cleaned = turkish_capitalize(cleaned.rstrip("."))
            norm = turkish_lower(cleaned)
            if norm not in seen_norm:
                seen_norm.add(norm)
                candidates.append(cleaned)

    return candidates[:12]


def _extract_tags_from_text(title: str, text: str) -> list[str]:
    """Extract smart topic tags using domain matching and keyword frequencies."""
    combined = f"{title}\n{text}"
    low_combined = turkish_lower(combined)
    tags: list[str] = []

    for topic, kws in TOPIC_KEYWORDS.items():
        if any(kw in low_combined for kw in kws):
            tags.append(topic)

    tokens = _tokenize(_strip_markdown(combined))
    freq = Counter(tokens)
    # Give title words extra weight
    for t_tok in _tokenize(title):
        freq[t_tok] += 3

    for word, _count in freq.most_common(12):
        if len(tags) >= 6:
            break
        if len(word) >= 3 and word not in tags:
            # Avoid adding a word that is essentially already covered by a domain tag
            if not any(word in t or t in word for t in tags):
                tags.append(word[:25])

    return tags[:6] if tags else ["genel"]


def _normalize_punctuation(text: str) -> str:
    """Fix common spacing typos around punctuation without breaking decimals, URLs, or filenames."""
    out = re.sub(r"\s{2,}", " ", text)
    out = re.sub(r"\s+([.,!?;:])", r"\1", out)
    out = re.sub(r"([,;!?])([^\s\d\"')\]])", r"\1 \2", out)
    # Add missing space after period only if followed by a capitalized word or 5+ letter word
    out = re.sub(
        r"(?<!www)\.([A-ZÇĞİÖŞÜ][a-zçğıöşü]+|[a-zçğıöşü]{5,})",
        r". \1",
        out,
    )
    return out


class LocalAIEngine:
    """Zero-dependency offline Turkish/English NLP engine for instant AI note actions."""

    def run(
        self,
        action: str,
        title: str,
        content: str,
        selected_text: str = "",
        custom_prompt: str = "",
        target_lang: str = "en",
        all_notes: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        target = selected_text.strip() or content.strip()

        if action == "summarize":
            return self._summarize(title, target)
        if action == "tasks":
            return self._tasks(target)
        if action == "improve":
            return self._improve(target)
        if action == "bulletize":
            return self._bulletize(target)
        if action == "expand":
            return self._expand(title, target)
        if action == "tags":
            return self._tags(title, target)
        if action == "translate":
            return self._translate_notice(target, target_lang)
        if action == "ask":
            return self._ask(custom_prompt, title, content, all_notes or [])
        if action == "custom":
            return self._custom(custom_prompt, title, target, all_notes or [])
        raise ValueError(f"Desteklenmeyen AI işlemi: {action}")

    def _summarize(self, title: str, text: str) -> dict[str, Any]:
        if not text:
            return {
                "result": "Özetlenecek yeterli metin bulunamadı.",
                "summary_text": "",
            }

        sentences = _split_sentences(text)
        if len(sentences) <= 2:
            short = " ".join(sentences) if sentences else text[:240]
            return {
                "result": f"### Özet\n{short}\n\n- Not zaten oldukça kısa ve öz.",
                "summary_text": short[:280],
            }

        tokens_all = _tokenize(text)
        freq = Counter(tokens_all)
        max_freq = max(freq.values()) if freq else 1
        title_tokens = set(_tokenize(title))

        scored: list[tuple[float, int, str, set[str]]] = []
        total = len(sentences)
        for idx, sent in enumerate(sentences):
            s_tokens = _tokenize(sent)
            if not s_tokens:
                continue
            tf_score = sum(freq[t] / max_freq for t in s_tokens) / max(len(s_tokens), 3)
            pos_bonus = 0.25 if idx == 0 else (0.12 if idx < 3 or idx == total - 1 else 0.0)
            cue_bonus = 0.22 * sum(1 for t in s_tokens if t in CUE_WORDS)
            title_bonus = 0.20 * len(set(s_tokens) & title_tokens)
            length_penalty = -0.15 if len(s_tokens) < 4 else 0.0
            score = tf_score + pos_bonus + cue_bonus + title_bonus + length_penalty
            scored.append((score, idx, sent, set(s_tokens)))

        scored.sort(key=lambda x: x[0], reverse=True)

        selected: list[tuple[int, str]] = []
        selected_sets: list[set[str]] = []
        target_count = min(4, max(2, math.ceil(len(sentences) * 0.45)))

        for _score, idx, sent, tset in scored:
            if any(_jaccard_similarity(tset, prev) > 0.55 for prev in selected_sets):
                continue
            selected.append((idx, sent))
            selected_sets.append(tset)
            if len(selected) >= target_count:
                break

        selected.sort(key=lambda x: x[0])
        lead_summary = " ".join(s for _, s in selected[:2])
        bullets = "\n".join(f"- {s}" for _, s in selected)
        keywords = ", ".join(w for w, _ in freq.most_common(5))

        md = f"### Özet\n{lead_summary}\n\n### Öne Çıkan Noktalar\n{bullets}"
        if keywords:
            md += f"\n\n**Anahtar Kavramlar:** {keywords}"

        return {"result": md, "summary_text": lead_summary[:320]}

    def _tasks(self, text: str) -> dict[str, Any]:
        tasks = _extract_tasks_from_text(text)
        if not tasks:
            return {
                "result": (
                    "Bu metinde net bir eylem/görev cümlesi tespit edilemedi.\n\n"
                    "> İpucu: *'X tamamlanmalı'*, *'Y dokümanını hazırla'* veya `- [ ] ...` biçiminde maddeler yazarsanız otomatik çıkarılır."
                ),
                "extracted_tasks": [],
            }
        checklist = "\n".join(f"- [ ] {t}" for t in tasks)
        return {
            "result": f"### Çıkarılan Görevler ({len(tasks)})\n{checklist}",
            "extracted_tasks": tasks,
        }

    def _improve(self, text: str) -> dict[str, Any]:
        if not text:
            return {"result": "İyileştirilecek metin bulunamadı."}

        # Preserve fenced code blocks while normalizing prose
        code_blocks: list[str] = []

        def _hold_code(match: re.Match[str]) -> str:
            code_blocks.append(match.group(0))
            return f"@@CODEBLOCK_{len(code_blocks) - 1}@@"

        working = re.sub(r"```[\s\S]*?```", _hold_code, text)
        lines = [line.rstrip() for line in working.splitlines()]
        cleaned_lines: list[str] = []

        for raw in lines:
            line = raw.strip()
            if not line:
                if cleaned_lines and cleaned_lines[-1] != "":
                    cleaned_lines.append("")
                continue

            if line.startswith("@@CODEBLOCK_"):
                cleaned_lines.append(line)
                continue

            # Normalize markdown headings
            heading_match = re.match(r"^(#{1,6})\s*(.+)$", line)
            if heading_match:
                hashes, htext = heading_match.groups()
                cleaned_lines.append(f"{hashes} {turkish_capitalize(htext.strip())}")
                continue

            # Normalize bullet / checkbox items
            bullet_match = re.match(r"^([-*+])\s*(\[[ xX]\])?\s*(.+)$", line)
            if bullet_match:
                _b, chk, body = bullet_match.groups()
                body = _normalize_punctuation(body)
                prefix = f"- {chk.lower()} " if chk else "- "
                cleaned_lines.append(f"{prefix}{turkish_capitalize(body.strip())}")
                continue

            # Clean prose punctuation and split overly long dense paragraphs
            line = _normalize_punctuation(line)
            sents = [turkish_capitalize(s.strip()) for s in re.split(r"(?<=[.!?])\s+", line) if s.strip()]
            if len(line) > 320 and len(sents) > 2:
                for i in range(0, len(sents), 2):
                    cleaned_lines.append(" ".join(sents[i : i + 2]))
                    cleaned_lines.append("")
            else:
                polished = " ".join(sents) if sents else turkish_capitalize(line)
                if polished and polished[-1] not in ".!?:;\"')":
                    polished += "."
                cleaned_lines.append(polished)

        result = "\n".join(cleaned_lines).strip()
        for idx, block in enumerate(code_blocks):
            result = result.replace(f"@@CODEBLOCK_{idx}@@", block)
        return {"result": result}

    def _bulletize(self, text: str) -> dict[str, Any]:
        if not text:
            return {"result": "Maddeleştirilecek metin bulunamadı."}

        out_lines: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("#"):
                out_lines.append(f"\n{line}")
                continue
            if re.match(r"^[-*+]\s+", line):
                out_lines.append(f"- {turkish_capitalize(re.sub(r'^[-*+]\s+', '', line))}")
                continue
            normalized = _normalize_punctuation(line)
            sents = re.split(r"(?<=[.!?])\s+", normalized)
            for s in sents:
                clean = s.strip(" -•\t")
                if clean:
                    out_lines.append(f"- {turkish_capitalize(clean)}")

        return {"result": "\n".join(out_lines).strip()}

    def _expand(self, title: str, text: str) -> dict[str, Any]:
        if not text and not title:
            return {"result": "Genişletilecek içerik bulunamadı."}

        heading = title.strip() or "Konu Detaylandırması"
        points = [
            re.sub(r"^[-*+#\s]+", "", line).strip()
            for line in text.splitlines()
            if line.strip()
        ]
        if len(points) <= 1 and text:
            points = _split_sentences(text) or [text]

        sections: list[str] = [
            f"# {heading}",
            "",
            "## Genel Bakış ve Amaç",
            f"Bu not, **{heading}** başlığı altındaki temel fikirleri uygulanabilir adımlara ve yapılandırılmış alt başlıklara dönüştürmek için genişletilmiştir.",
            "",
            "## Detaylandırılmış Başlıklar",
        ]

        for idx, pt in enumerate(points[:8], start=1):
            clean_pt = turkish_capitalize(pt.rstrip("."))
            sections.append(f"### {idx}. {clean_pt}")
            sections.append(
                f"- **Kapsam:** {clean_pt} konusunun mevcut hedeflerle bağlantısını ve beklenen çıktısını netleştirin."
            )
            sections.append(
                "- **Uygulama Yaklaşımı:** Küçük, doğrulanabilir adımlara bölerek öncelik sırasına göre ilerleyin."
            )
            sections.append("- **Başarı Kriteri:** Tamamlandığını ölçecek somut bir çıktı veya kontrol noktası belirleyin.")
            sections.append("")

        extracted = _extract_tasks_from_text(text)
        sections.append("## Sonraki Adımlar")
        if extracted:
            for task in extracted[:5]:
                sections.append(f"- [ ] {task}")
        else:
            sections.append("- [ ] Öncelikli maddeler için tarih ve sorumlu belirle")
            sections.append("- [ ] İlk prototip veya taslak çıktıyı gözden geçir")

        return {"result": "\n".join(sections).strip()}

    def _tags(self, title: str, text: str) -> dict[str, Any]:
        suggested_tags = _extract_tags_from_text(title, text)
        suggested_title = title.strip()

        if not suggested_title or turkish_lower(suggested_title) in {"başlıksız not", "yeni not", "untitled"}:
            sentences = _split_sentences(text)
            if sentences:
                words = sentences[0].split()[:7]
                suggested_title = " ".join(words).rstrip(".,:;")
            elif suggested_tags:
                suggested_title = " / ".join(t.capitalize() for t in suggested_tags[:2])

        tag_pills = " ".join(f"`#{t}`" for t in suggested_tags)
        md = f"### Önerilen Etiketler\n{tag_pills}"
        if suggested_title and suggested_title != title.strip():
            md += f"\n\n### Önerilen Başlık\n**{suggested_title}**"

        return {
            "result": md,
            "suggested_tags": suggested_tags,
            "suggested_title": suggested_title,
        }

    def _translate_notice(self, text: str, target_lang: str) -> dict[str, Any]:
        lang_label = "İngilizce" if target_lang == "en" else "Türkçe"
        return {
            "result": (
                f"**Bilgi (Yerel Çevrimdışı Mod):** Tam cümle çevirisi ({lang_label}) için bir LLM sağlayıcısı gereklidir.\n\n"
                "Ayarlar'dan **Google Gemini**, **OpenAI** veya yerel **Ollama** yapılandırarak tek tıkla doğal çeviri alabilirsiniz.\n\n"
                f"**Seçili Metin Uzunluğu:** {len(text)} karakter"
            )
        }

    def _ask(
        self,
        question: str,
        title: str,
        content: str,
        all_notes: list[dict[str, Any]],
    ) -> dict[str, Any]:
        q = question.strip()
        if not q:
            return {"result": "Lütfen bir soru yazın."}

        q_tokens = _tokenize(q)
        q_prefixes = {t[:5] for t in q_tokens if len(t) >= 4}

        corpus = all_notes if all_notes else [{"id": "current", "title": title or "Aktif Not", "content": content}]
        matches: list[tuple[float, dict[str, Any], str]] = []

        for note in corpus:
            n_title = note.get("title") or "Başlıksız Not"
            n_content = note.get("content") or ""
            segments = _split_sentences(f"{n_title}. {n_content}")
            for seg in segments:
                s_tokens = _tokenize(seg)
                if not s_tokens:
                    continue
                exact_hits = sum(1 for t in s_tokens if t in q_tokens)
                prefix_hits = sum(1 for t in s_tokens if len(t) >= 4 and t[:5] in q_prefixes)
                score = exact_hits * 2.0 + prefix_hits * 1.1
                if score > 0:
                    matches.append((score, note, seg))

        matches.sort(key=lambda x: x[0], reverse=True)
        if not matches:
            return {
                "result": (
                    f"**Soru:** {q}\n\n"
                    "Notlarınızda bu soruyla doğrudan eşleşen bir ifade bulunamadı. "
                    "Farklı anahtar kelimeler deneyebilir veya daha derin anlamsal yanıtlar için Ayarlar'dan Gemini / OpenAI / Ollama bağlayabilirsiniz."
                ),
                "citations": [],
            }

        top = matches[:5]
        citations: list[dict[str, str]] = []
        seen_ids: set[str] = set()
        bullet_lines: list[str] = []

        for _score, note, seg in top:
            nid = str(note.get("id", ""))
            ntitle = note.get("title") or "Başlıksız Not"
            if nid and nid not in seen_ids:
                seen_ids.add(nid)
                citations.append({"id": nid, "title": ntitle})
            bullet_lines.append(f"- **{ntitle}:** {seg}")

        md = (
            f"### Notlarınıza Göre Bulunan Yanıtlar\n"
            f"**Soru:** *{q}*\n\n"
            + "\n".join(bullet_lines)
        )
        return {"result": md, "citations": citations}

    def _custom(
        self,
        prompt: str,
        title: str,
        target: str,
        all_notes: list[dict[str, Any]],
    ) -> dict[str, Any]:
        low = turkish_lower(prompt)
        if any(k in low for k in ("özet", "ozet", "kısalt", "summary")):
            return self._summarize(title, target)
        if any(k in low for k in ("görev", "gorev", "aksiyon", "yapılacak", "todo", "task")):
            return self._tasks(target)
        if any(k in low for k in ("madde", "liste", "bullet")):
            return self._bulletize(target)
        if any(k in low for k in ("iyileştir", "düzelt", "düzenle", "polish", "improve")):
            return self._improve(target)
        if any(k in low for k in ("genişlet", "detay", "açıkla", "expand")):
            return self._expand(title, target)
        if any(k in low for k in ("etiket", "tag", "başlık")):
            return self._tags(title, target)
        return self._ask(prompt, title, target, all_notes)


def _http_post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 45) -> dict[str, Any]:
    """Perform an HTTP POST with JSON payload using Python standard library."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json; charset=utf-8", **headers}
    req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except urllib.error.HTTPError as err:
        err_body = err.read().decode("utf-8", errors="replace")
        detail = err_body[:300]
        try:
            parsed = json.loads(err_body)
            if isinstance(parsed.get("error"), dict):
                detail = parsed["error"].get("message", detail)
            elif isinstance(parsed.get("error"), str):
                detail = parsed["error"]
        except json.JSONDecodeError:
            pass
        raise AIProviderError(f"HTTP {err.code}: {detail}") from err
    except urllib.error.URLError as err:
        raise AIProviderError(f"Bağlantı hatası: {err.reason}") from err
    except TimeoutError as err:
        raise AIProviderError("İstek zaman aşımına uğradı.") from err


def _build_llm_messages(
    action: str,
    title: str,
    content: str,
    selected_text: str,
    custom_prompt: str,
    target_lang: str,
    tone: str,
    language: str,
    all_notes: list[dict[str, Any]] | None,
) -> tuple[str, str]:
    """Build system and user prompts for external LLM providers."""
    out_lang = "Türkçe" if language == "tr" else "English"
    system_prompt = (
        "Sen NotZeka içinde çalışan uzman bir yapay zeka not asistanısın. "
        f"Yanıtlarını temiz Markdown biçiminde, {tone} tonda ve varsayılan olarak {out_lang} dilinde ver. "
        "Gereksiz giriş/kapanış cümleleri yazma; doğrudan istenen çıktıyı üret."
    )

    target_text = selected_text.strip() or content.strip()
    action_instructions = {
        "summarize": "Aşağıdaki notu özetle. Kısa bir '### Özet' paragrafı ve altında '### Öne Çıkan Noktalar' başlığıyla 3-5 madde yaz.",
        "tasks": "Aşağıdaki nottan tüm uygulanabilir görevleri ve aksiyon maddelerini çıkar. Her maddeyi '- [ ] ...' biçiminde Markdown görev listesi olarak yaz.",
        "improve": "Aşağıdaki metnin yazımını, akıcılığını, noktalama işaretlerini ve Markdown yapısını anlamını bozmadan iyileştir. Sadece iyileştirilmiş metni döndür.",
        "bulletize": "Aşağıdaki metni taranması kolay, mantıklı gruplanmış temiz Markdown madde işaretlerine dönüştür.",
        "expand": "Aşağıdaki kısa notu/taslağı uygun alt başlıklar, açıklamalar ve somut sonraki adımlar ekleyerek profesyonel bir nota genişlet.",
        "tags": "Aşağıdaki not için 3-6 adet kısa, küçük harfli hashtag (#etiket) ve gerekiyorsa daha iyi bir başlık öner.",
        "translate": f"Aşağıdaki metni doğal ve akıcı biçimde {'İngilizceye' if target_lang == 'en' else 'Türkçeye'} çevir. Biçimlendirmeyi koru.",
    }

    if action == "ask":
        if all_notes:
            # Retrieve top candidate notes by lexical match to stay compact & accurate
            q_tokens = set(_tokenize(custom_prompt))
            ranked = []
            for n in all_notes:
                blob = f"{n.get('title', '')} {n.get('content', '')}"
                overlap = len(q_tokens & set(_tokenize(blob)))
                ranked.append((overlap, n))
            ranked.sort(key=lambda x: x[0], reverse=True)
            chosen = [n for _, n in ranked[:6]]
            context_blocks = "\n\n---\n\n".join(
                f"[Not: {n.get('title') or 'Başlıksız'}]\n{(n.get('content') or '')[:1800]}"
                for n in chosen
            )
            user_prompt = (
                f"Kullanıcının sorusu: {custom_prompt}\n\n"
                f"Aşağıdaki kullanıcı notlarına dayanarak soruyu yanıtla ve hangi nottan yararlandığını belirt:\n\n{context_blocks}"
            )
        else:
            user_prompt = (
                f"Not Başlığı: {title or 'Başlıksız'}\n"
                f"Not İçeriği:\n{content}\n\n"
                f"Soru: {custom_prompt}\n\nNot içeriğine dayanarak net ve doğru bir yanıt ver."
            )
        return system_prompt, user_prompt

    if action == "custom":
        instruction = custom_prompt.strip() or "Bu notu analiz et ve faydalı öneriler sun."
        user_prompt = (
            f"Talimat: {instruction}\n\n"
            f"Not Başlığı: {title or 'Başlıksız'}\n"
            f"Hedef Metin:\n{target_text}"
        )
        return system_prompt, user_prompt

    instruction = action_instructions.get(action, "Bu metni analiz et.")
    user_prompt = (
        f"{instruction}\n\n"
        f"Not Başlığı: {title or 'Başlıksız'}\n"
        f"Metin:\n{target_text}"
    )
    return system_prompt, user_prompt


def _call_gemini(settings: dict[str, Any], system_prompt: str, user_prompt: str, timeout: int = 45) -> str:
    api_key = settings.get("gemini_api_key", "").strip()
    if not api_key:
        raise AIProviderError("Gemini API anahtarı yapılandırılmamış.")
    model = settings.get("gemini_model", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.4},
    }
    data = _http_post_json(url, payload, headers={}, timeout=timeout)
    candidates = data.get("candidates") or []
    if not candidates:
        raise AIProviderError("Gemini yanıt üretmedi.")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(str(p.get("text", "")) for p in parts).strip()
    if not text:
        raise AIProviderError("Gemini boş yanıt döndürdü.")
    return text


def _call_openai(settings: dict[str, Any], system_prompt: str, user_prompt: str, timeout: int = 45) -> str:
    api_key = settings.get("openai_api_key", "").strip()
    if not api_key:
        raise AIProviderError("OpenAI API anahtarı yapılandırılmamış.")
    base_url = (settings.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
    model = settings.get("openai_model", "gpt-4o-mini").strip() or "gpt-4o-mini"
    url = f"{base_url}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.4,
    }
    data = _http_post_json(
        url,
        payload,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=timeout,
    )
    choices = data.get("choices") or []
    if not choices:
        raise AIProviderError("OpenAI yanıt üretmedi.")
    text = str(choices[0].get("message", {}).get("content", "")).strip()
    if not text:
        raise AIProviderError("OpenAI boş yanıt döndürdü.")
    return text


def _call_ollama(settings: dict[str, Any], system_prompt: str, user_prompt: str, timeout: int = 60) -> str:
    base_url = (settings.get("ollama_url") or "http://localhost:11434").rstrip("/")
    model = settings.get("ollama_model", "llama3.2").strip() or "llama3.2"
    url = f"{base_url}/api/chat"
    payload = {
        "model": model,
        "stream": False,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    data = _http_post_json(url, payload, headers={}, timeout=timeout)
    text = str(data.get("message", {}).get("content", "")).strip()
    if not text:
        raise AIProviderError("Ollama boş yanıt döndürdü.")
    return text


PROVIDER_DISPATCH = {
    "gemini": _call_gemini,
    "openai": _call_openai,
    "ollama": _call_ollama,
}


class HybridAIEngine:
    """Orchestrates external LLM providers and automatic local offline fallback."""

    def __init__(self) -> None:
        self.local = LocalAIEngine()

    def run_action(
        self,
        settings: dict[str, Any],
        action: str,
        title: str = "",
        content: str = "",
        selected_text: str = "",
        custom_prompt: str = "",
        target_lang: str = "en",
        all_notes: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        provider = (settings.get("ai_provider") or "local").strip().lower()
        fallback_enabled = str(settings.get("fallback_to_local", "true")).lower() == "true"

        if provider == "local" or provider not in PROVIDER_DISPATCH:
            out = self.local.run(
                action=action,
                title=title,
                content=content,
                selected_text=selected_text,
                custom_prompt=custom_prompt,
                target_lang=target_lang,
                all_notes=all_notes,
            )
            out["provider_used"] = "local"
            out["fallback_used"] = False
            out["notice"] = ""
            return out

        system_prompt, user_prompt = _build_llm_messages(
            action=action,
            title=title,
            content=content,
            selected_text=selected_text,
            custom_prompt=custom_prompt,
            target_lang=target_lang,
            tone=settings.get("ai_tone", "profesyonel"),
            language=settings.get("ai_language", "tr"),
            all_notes=all_notes,
        )

        try:
            raw_text = PROVIDER_DISPATCH[provider](settings, system_prompt, user_prompt)
            out: dict[str, Any] = {
                "result": raw_text,
                "provider_used": provider,
                "fallback_used": False,
                "notice": "",
            }
            if action == "summarize":
                first_para = raw_text.replace("### Özet", "").strip().splitlines()[0:2]
                out["summary_text"] = " ".join(
                    re.sub(r"^[#*\-\s]+", "", line) for line in first_para if line.strip()
                )[:320]
            elif action == "tasks":
                out["extracted_tasks"] = _extract_tasks_from_text(raw_text)
            elif action == "tags":
                found_tags = [
                    t.lower()
                    for t in re.findall(r"#([a-zA-ZçğıöşüÇĞİÖŞÜ0-9_-]{2,30})", raw_text)
                ]
                seen: set[str] = set()
                deduped = [t for t in found_tags if not (t in seen or seen.add(t))]
                out["suggested_tags"] = deduped[:6] or _extract_tags_from_text(title, content)
            return out
        except AIProviderError as err:
            if not fallback_enabled:
                raise
            out = self.local.run(
                action=action,
                title=title,
                content=content,
                selected_text=selected_text,
                custom_prompt=custom_prompt,
                target_lang=target_lang,
                all_notes=all_notes,
            )
            out["provider_used"] = "local"
            out["fallback_used"] = True
            out["notice"] = f"{provider.capitalize()} kullanılamadı ({err}); Yerel AI devreye girdi."
            return out

    def test_connection(self, settings: dict[str, Any], provider_override: str | None = None) -> dict[str, Any]:
        """Verify connectivity to the configured AI provider."""
        provider = (provider_override or settings.get("ai_provider") or "local").strip().lower()
        t0 = time.monotonic()

        if provider == "local":
            return {
                "ok": True,
                "provider": "local",
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "message": "Yerel Çevrimdışı AI motoru aktif ve kullanıma hazır.",
            }

        if provider not in PROVIDER_DISPATCH:
            return {
                "ok": False,
                "provider": provider,
                "latency_ms": 0,
                "message": f"Bilinmeyen sağlayıcı: {provider}",
            }

        try:
            reply = PROVIDER_DISPATCH[provider](
                settings,
                "Respond with one short sentence confirming connection.",
                "Merhaba, bağlantı testi. Kısaca 'Bağlantı başarılı' yaz.",
                timeout=15,
            )
            return {
                "ok": True,
                "provider": provider,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "message": f"{provider.capitalize()} bağlantısı başarılı: {reply[:100]}",
            }
        except AIProviderError as err:
            return {
                "ok": False,
                "provider": provider,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "message": str(err),
            }
