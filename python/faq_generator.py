"""Generate FAQ pairs from knowledge base markdown files.

Reads each knowledge file and produces question/answer pairs suitable
for the template-based fallback tier (Tier 3). Questions are derived
from the file's title, category, and tags. Answers are the first
paragraph or a condensed version of the content.

Usage:
    python faq_generator.py --knowledge-dir ../knowledge --output ../public/faq.json
"""

import argparse
import json
import os
import re

import yaml

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)

# Category-specific question templates
QUESTION_TEMPLATES: dict[str, list[str]] = {
    "resume": [
        "Tell me about your {title}",
        "What is your {title}?",
    ],
    "projects": [
        "Tell me about {title}",
        "What is {title}?",
        "How does {title} work?",
    ],
    "philosophy": [
        "What is your {title}?",
        "Tell me about your approach to {tag_topic}",
    ],
    "personality": [
        "Tell me {title}",
        "What are your {title}?",
    ],
}

# Starter / overview questions added regardless of content
STARTER_FAQS = [
    {
        "question": "Tell me about your experience",
        "answer": (
            "Since October 2026 I have been a Technical Product Manager at "
            "4T Manufacturing, building AI automation for inventory reports, "
            "a live production-floor dashboard from ShopKeeper data, and "
            "consolidated Bills of Materials (BOMs) for client jobs. Before "
            "that I spent about seven years in QA automation and software "
            "development, most recently at Prudential Financial from July "
            "2025 to August 2026. Want to know about a specific role or project?"
        ),
        "keywords": ["experience", "work", "career", "background", "resume"],
        "category": "resume",
        "suggestions": [
            {"label": "What's your tech stack?", "query": "What's your tech stack?"},
            {"label": "Show me your projects", "query": "Tell me about your projects"},
        ],
    },
    # "Show me your projects" is generated dynamically — see _build_projects_overview()
    {
        "question": "What's your tech stack?",
        "answer": (
            "My primary languages are Python, SQL, and TypeScript. For testing: "
            "Playwright, Selenium, pytest, Vitest, axe-core, PIL/Pillow. "
            "For infrastructure: Docker, GitHub Actions, shell scripting. "
            "Frontend: React, Tailwind CSS, Vite, Canvas API, WebAssembly. "
            "I also work with REST APIs, JSON Schema validation, and "
            "event streaming concepts."
        ),
        "keywords": ["tech", "stack", "tools", "languages", "skills", "technologies"],
        "category": "resume",
        "suggestions": [
            {"label": "Tell me about your experience", "query": "Tell me about your experience"},
            {"label": "What's your testing philosophy?", "query": "What is your testing philosophy?"},
        ],
    },
    {
        "question": "Did you manage anyone at Prudential?",
        "answer": (
            "No, I was not a manager at Prudential. I mentored 3 junior QA "
            "engineers through code reviews, pair-testing, and shift-left practices."
        ),
        "keywords": ["manage", "manager", "mentor", "mentoring", "prudential"],
        "category": "resume",
        "suggestions": [],
    },
    {
        "question": "Are there live demos of your projects?",
        "answer": (
            "Yes. The projects on my Work page have live demos you can open "
            "and try in the browser. Each project card links to its demo and its code."
        ),
        "keywords": ["demo", "demos", "live", "projects"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "What model does this assistant use?",
        "answer": (
            "Three tiers. First a keyword map matches your question to a known "
            "answer. Then an in-browser model, Phi-3 or Qwen2 depending on your "
            "device, answers from my portfolio facts. If neither fits, you get a "
            "plain fallback with my contact links. Questions are logged "
            "anonymously to improve answers."
        ),
        "keywords": ["model", "tiers", "assistant", "phi-3", "qwen2"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "Tell me about the Essay grader and video interview tools.",
        "answer": (
            "At iSchoolConnect I tested two AI tools used in admissions: an Essay/SOP "
            "grader that assessed confidence, structure, plagiarism, and grammar, and "
            "a video interview analyzer that evaluated behavioral traits, confidence "
            "scores, facial expressions, and signs of cheating. I ran functional and "
            "API tests on both tools, which used machine learning models."
        ),
        "keywords": ["essay", "sop", "grader", "video", "interview", "admissions"],
        "category": "resume",
        "suggestions": [],
    },
    {
        "question": "Which browsers did you test on at Quantiphi?",
        "answer": (
            "At Quantiphi I executed functional, unit, and cross-browser testing "
            "across Chrome, Firefox, IE, and Opera, remediating 80+ pre-launch UI "
            "defects before every production release across all four product lines."
        ),
        "keywords": ["browsers", "chrome", "firefox", "opera", "cross-browser", "quantiphi"],
        "category": "resume",
        "suggestions": [],
    },
    {
        "question": "How has your career progressed?",
        "answer": (
            "I went from intern to full-time Quality Analyst at Quantiphi, then to "
            "Product Quality Specialist II at iSchoolConnect, then QA and Automation "
            "Engineer at UL Solutions, then Software Engineer in Test at Prudential, "
            "and since October 2026 I have been a Technical Product Manager at 4T "
            "Manufacturing. Each step added scope: bigger suites, bigger teams, and "
            "more ownership of strategy and delivery."
        ),
        "keywords": ["progressed", "progression", "trajectory", "career", "intern"],
        "category": "resume",
        "suggestions": [],
    },
    {
        "question": "What happens if my browser has no WebGPU?",
        "answer": (
            "If your browser has no WebGPU, the assistant falls back to a smaller in- "
            "browser model, Qwen2 via WASM. If neither works, or while a model is "
            "downloading, it answers from a keyword map matched to known answers, "
            "with a plain fallback and my contact links if nothing fits. Questions "
            "are logged anonymously to improve answers."
        ),
        "keywords": ["webgpu", "wasm", "qwen2", "browser", "fallback"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "Why did you build the AI Test Generator?",
        "answer": (
            "I built it to bridge the gap between manual QA descriptions and "
            "executable test scripts. You describe what to test in plain English or "
            "record your clicks, and an in-browser LLM writes categorized test code, "
            "runs it against a sandbox, and exports to Playwright or Cypress. Other "
            "generators need API keys, cloud accounts, or subscriptions; this one "
            "runs the model in the browser tab."
        ),
        "keywords": ["why", "generator", "bridge", "manual", "descriptions"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "Can I ignore dynamic content in diffs?",
        "answer": (
            "Yes. In the Visual Regression Lab you can draw ignore regions to exclude "
            "dynamic content from the diff. You can also tune the color distance "
            "threshold, set a mismatch percentage gate, control anti-aliasing, and "
            "customize the diff highlight color."
        ),
        "keywords": ["ignore", "regions", "dynamic", "diffs", "visual", "regression"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "Does the SQL workbench support window functions and CTEs?",
        "answer": (
            "Yes. The SQL Analytics Workbench is backed by DuckDB compiled to "
            "WebAssembly, so the SQL dialect supports window functions, CTEs, "
            "aggregations, and joins. You write queries against preloaded datasets "
            "and see results as tables or charts."
        ),
        "keywords": ["window", "functions", "cte", "ctes", "sql", "duckdb"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "Why did you build the Event-Stream Playground?",
        "answer": (
            "I built it to internalize how distributed event systems behave under "
            "pressure and to understand Kafka partition mechanics deeply enough to "
            "teach them. It is a learning project: I have no verified professional "
            "Kafka work in my roles, and I won't claim otherwise."
        ),
        "keywords": ["why", "event-stream", "kafka", "learning", "partition"],
        "category": "projects",
        "suggestions": [],
    },
]


def _build_projects_overview(knowledge_dir: str) -> dict:
    """Build 'Show me your projects' FAQ from actual knowledge files."""
    projects_dir = os.path.join(knowledge_dir, "projects")
    titles: list[str] = []
    if not os.path.isdir(projects_dir):
        return {
            "question": "Show me your projects",
            "answer": "I've built interactive playgrounds that run in the browser. Want details?",
            "keywords": ["projects", "portfolio", "built", "playground", "work", "demos"],
            "category": "projects",
            "suggestions": [],
        }
    for fname in sorted(os.listdir(projects_dir)):
        if not fname.endswith(".md"):
            continue
        with open(os.path.join(projects_dir, fname), encoding="utf-8") as f:
            text = f.read()
        match = FRONTMATTER_RE.match(text)
        if match:
            meta = yaml.safe_load(match.group(1)) or {}
            titles.append(meta.get("title", fname.replace(".md", "")))

    count = len(titles)
    names = ", ".join(titles)
    answer = (
        f"I've built {count} interactive playgrounds that run in the browser, "
        f"no signup needed: {names}. "
        f"Questions are logged anonymously to improve answers. "
        f"Want details on any of them?"
    )

    suggestions = []
    for title in titles[:4]:
        words = title.split()
        label = " ".join(words[:3]) if len(words) > 3 else title
        suggestions.append({"label": label, "query": f"Tell me about {title}"})

    return {
        "question": "Show me your projects",
        "answer": answer,
        "keywords": ["projects", "portfolio", "built", "playground", "work", "demos"],
        "category": "projects",
        "suggestions": suggestions,
    }


def _extract_first_paragraph(body: str) -> str:
    """Get the first meaningful paragraph from markdown body."""
    lines = body.strip().split("\n")
    paragraph_lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped and paragraph_lines:
            break
        if stripped and not stripped.startswith("#"):
            paragraph_lines.append(stripped)
    return " ".join(paragraph_lines)


def _tags_to_keywords(tags: list[str]) -> list[str]:
    """Expand tags into keyword variants."""
    keywords = []
    for tag in tags:
        keywords.append(tag.lower())
        # Split hyphenated tags
        if "-" in tag:
            keywords.extend(tag.lower().split("-"))
    return list(set(keywords))


def generate_faq(knowledge_dir: str) -> list[dict]:
    """Generate FAQ entries from all markdown files in knowledge_dir."""
    faqs = []

    for root, _dirs, files in os.walk(knowledge_dir):
        for fname in sorted(files):
            if not fname.endswith(".md"):
                continue

            filepath = os.path.join(root, fname)
            with open(filepath, encoding="utf-8") as f:
                text = f.read()

            match = FRONTMATTER_RE.match(text)
            if not match:
                continue

            metadata = yaml.safe_load(match.group(1)) or {}
            body = text[match.end():].strip()

            title = metadata.get("title", fname.replace(".md", ""))
            category = metadata.get("category", os.path.basename(root))
            tags = metadata.get("tags", [])

            answer = _extract_first_paragraph(body)
            if not answer:
                continue

            keywords = _tags_to_keywords(tags)
            keywords.append(title.lower())

            templates = QUESTION_TEMPLATES.get(category, ["Tell me about {title}"])

            for template in templates:
                tag_topic = tags[0] if tags else title.lower()
                question = template.format(title=title, tag_topic=tag_topic)
                faqs.append({
                    "question": question,
                    "answer": answer,
                    "keywords": keywords,
                    "category": category,
                    "suggestions": [],
                })

    return faqs


def write_faq_json(knowledge_dir: str, output_path: str) -> list[dict]:
    """Generate FAQs and write to JSON file, including starter FAQs."""
    projects_overview = _build_projects_overview(knowledge_dir)
    faqs = STARTER_FAQS + [projects_overview] + generate_faq(knowledge_dir)

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(faqs, f, indent=2)

    return faqs


def main():
    parser = argparse.ArgumentParser(description="Generate FAQ from knowledge base")
    parser.add_argument("--knowledge-dir", default="../knowledge")
    parser.add_argument("--output", default="../public/faq.json")
    args = parser.parse_args()

    faqs = write_faq_json(args.knowledge_dir, args.output)
    print(f"Generated {len(faqs)} FAQ entries → {args.output}")


if __name__ == "__main__":
    main()
