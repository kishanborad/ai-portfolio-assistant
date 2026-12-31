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

MAX_ANSWER_WORDS = 75


def count_words(answer: str) -> int:
    """Count whitespace-delimited words in an answer."""
    return len(answer.split())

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
            "2025 to August 2026."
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
    {
        "question": "Does Kanha support voice?",
        "answer": (
            "Yes, Kanha has voice services, along with a search service, conversation "
            "and memory stores, and integrations with 7 LLM providers. Kanha is a "
            "desktop-style AI assistant presented as a working desktop operating "
            "system in the browser, and it is not one of the seven projects featured "
            "on my portfolio site."
        ),
        "keywords": ["kanha", "voice", "zarvis", "providers"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "What does the NER step do in AI Document Intelligence?",
        "answer": (
            "The NER step runs named entity recognition in the browser via a "
            "Transformers.js worker, after OCR extracts the text with a Tesseract "
            "worker. The wizard then walks through entity recognition and document "
            "classification, entirely client-side."
        ),
        "keywords": ["ner", "entity", "recognition", "transformers", "document"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "Does Bug Hunt use axe-core?",
        "answer": (
            "Bug Hunt: Manual vs Automated runs three probe engines: "
            "accessibility probes powered by axe-core, functional probes, and visual "
            "probes, against demo scenarios including a health form, a metric board, "
            "a shop, and a travel blog."
        ),
        "keywords": ["bug", "hunt", "axe-core", "accessibility", "probes"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "Does the sentiment analysis system support batch processing?",
        "answer": (
            "The sentiment analysis system supports batch processing and part- "
            "of-speech tagging, with Swagger API docs. It has a FastAPI backend using "
            "TensorFlow and NLTK, and a Next.js frontend, combining a Morphological "
            "Sentence Pattern model with a convolutional neural network."
        ),
        "keywords": ["sentiment", "batch", "fastapi", "tensorflow", "next.js"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "What is your oldest project?",
        "answer": (
            "My oldest public project is the sentiment analysis system, from June "
            "2025. It is an ML and NLP project rather than a QA or delivery tool, and "
            "it is not one of the seven projects featured on my portfolio site."
        ),
        "keywords": ["oldest", "first", "project", "sentiment"],
        "category": "projects",
        "suggestions": [],
    },
    {
        "question": "How do you keep learning?",
        "answer": (
            "I learn by building. I follow conference talks and open-source repos, "
            "and when I want to understand a tool deeply I build a small project with "
            "it; each portfolio playground exists because I wanted to understand "
            "something well enough to teach it."
        ),
        "keywords": ["learning", "learn", "keep", "self-directed", "building"],
        "category": "personality",
        "suggestions": [],
    },
    {
        "question": "What is shift-left to you?",
        "answer": (
            "Shift-left means getting testing involved earlier, in design and code "
            "review, rather than waiting until something is ready to test. I "
            "introduced shift-left practices on a 12-engineer squad at Prudential and "
            "mentored 3 junior QA engineers through code reviews and pair-testing. I "
            "was not a formal leader or manager."
        ),
        "keywords": ["shift-left", "shift", "left", "earlier", "prudential"],
        "category": "philosophy",
        "suggestions": [],
    },
    {
        "question": "What did you publish on decision trees?",
        "answer": (
            "My experience page lists a literature study titled An Analysis of "
            "Decision Tree Pre-processing Techniques for Data Mining, in the IJARIIT "
            "NCRENB-2018 conference proceedings. The site card shows no authors or "
            "dates, so I can't give you more detail than the title and venue from "
            "verified sources."
        ),
        "keywords": ["decision", "tree", "ijariit", "published", "publication"],
        "category": "resume",
        "suggestions": [],
    },
    {
        "question": "What are you doing?",
        "answer": (
            "Right now I am a Technical Product Manager at 4T Manufacturing. "
            "I build AI automation scripts for inventory reports, a ShopKeeper "
            "dashboard tracking production-floor jobs and due dates, and "
            "consolidated Bills of Materials for client jobs. I also work with "
            "clients to gather requirements and provide day-to-day assistance."
        ),
        "keywords": ["doing", "currently", "current", "role", "work", "now"],
        "category": "resume",
        "suggestions": [],
    },
    {
        "question": "What is the best part of your work?",
        "answer": (
            "The best part is turning messy real-world problems into products "
            "people actually use. At 4T Manufacturing I build AI automation and "
            "a ShopKeeper dashboard that help the production floor see jobs, due "
            "dates, and readiness clearly. I enjoy connecting client needs, "
            "quality, and delivery so the final product works in real life."
        ),
        "keywords": ["best", "part", "favorite", "favourite", "enjoy", "love", "work"],
        "category": "personality",
        "suggestions": [],
    },
    {"question": 'What should I know about you?', "answer": 'I am Kishan Borad, based in California. Since October 2026 I have been a Technical Product Manager at 4T Manufacturing, building AI automation, a ShopKeeper production dashboard, and consolidated Bills of Materials. Before that I spent about seven years in QA automation and software development, most recently at Prudential Financial.', "keywords": ['know', 'about', 'bio', 'background'], "category": 'personality', "suggestions": []},
    {"question": 'What kind of work are you looking for?', "answer": 'I am targeting Product Owner, Associate Product Manager, Scrum Master, Agile Delivery Lead, and Associate Technical Program Manager roles, building on my current Technical Product Manager work at 4T Manufacturing and about seven years of QA and delivery experience.', "keywords": ['looking', 'target', 'roles', 'kind', 'work'], "category": 'personality', "suggestions": []},
    {"question": 'How many devices did you test at UL?', "answer": 'At UL Solutions I automated SAR testing for wireless certification across about 50 devices per week in an accredited compliance lab, standardizing manual spreadsheet tracking. That was part of my QA and Automation Engineer role from July 2024 to June 2025.', "keywords": ['devices', 'ul', 'sar', 'wireless'], "category": 'resume', "suggestions": []},
    {"question": 'List your projects.', "answer": 'My seven featured projects are AI Portfolio Assistant, AI Test Generator, Event-Stream Playground, Release Readiness Dashboard, SQL Analytics Workbench, Test Runner Playground, and Visual Regression Lab. Each has a live demo and code linked from my Work page.', "keywords": ['list', 'projects', 'featured', 'seven'], "category": 'projects', "suggestions": []},
    {"question": 'Which projects use AI or LLMs?', "answer": 'AI Portfolio Assistant uses an in-browser language model with retrieval from my knowledge base. AI Test Generator uses an in-browser LLM to write categorized test code from plain English or recorded clicks. Both run the model on your device.', "keywords": ['ai', 'llm', 'llms', 'projects', 'model'], "category": 'projects', "suggestions": []},
    {"question": 'Do you use RAG?', "answer": 'Yes, this assistant uses RAG, retrieval-augmented generation. A Python build script pre-embeds my knowledge base into 384-dimensional vectors using sentence-transformers. Your question is embedded in the browser, and the top five relevant chunks are injected into the model prompt as context.', "keywords": ['rag', 'retrieval', 'embeddings', 'vectors'], "category": 'projects', "suggestions": []},
    {"question": 'What controls does the visual regression tool have?', "answer": 'In the Visual Regression Lab you can tune the color distance threshold, set a mismatch percentage gate, control anti-aliasing, draw ignore regions to exclude dynamic content, and customize the diff highlight color. Custom upload mode accepts your own baseline and candidate images.', "keywords": ['visual', 'regression', 'controls', 'threshold', 'mismatch'], "category": 'projects', "suggestions": []},
    {"question": 'What charts can the SQL workbench make?', "answer": 'The SQL Analytics Workbench can visualize query results with six chart types via Observable Plot: bar, line, pie, scatter, area, and heatmap. Results can also stay in sortable tables.', "keywords": ['sql', 'charts', 'chart', 'workbench', 'observable'], "category": 'projects', "suggestions": []},
    {"question": 'What classification does AI Document Intelligence do?', "answer": 'AI Document Intelligence runs document classification entirely in the browser, after OCR extracts text and named entity recognition identifies entities. Classification supports custom category training, so documents can be sorted into categories you define.', "keywords": ['classification', 'document', 'categories', 'custom'], "category": 'projects', "suggestions": []},
    {"question": 'What report does Bug Hunt produce?', "answer": 'Bug Hunt presents findings as bug lists with pins and tooltips on the demo scenarios, plus a report card summarizing what the accessibility, functional, and visual probes found, showing what manual testing and automated probing each catch.', "keywords": ['bug', 'hunt', 'report', 'card', 'pins'], "category": 'projects', "suggestions": []},
    {"question": 'Tell me about your quantum computing publication.', "answer": 'My experience page lists a technology review titled Quantum Computing: An Ability to Change the World, published in TECH-NEXT magazine, Volume 3, Issue 1, on FlipHTML5. The site card shows no authors or dates, so I cannot give more detail from verified sources.', "keywords": ['quantum', 'computing', 'publication', 'tech-next'], "category": 'resume', "suggestions": []},
    {"question": "Tell me about yourself?", "answer": "I am Kishan Borad, Technical Product Manager at 4T Manufacturing since October 2026. I build AI automation for inventory reports, a production-floor dashboard from ShopKeeper data, and consolidated Bills of Materials. Before 4T, I spent about seven years in QA automation and software testing, most recently at Prudential.", "keywords": ["yourself", "introduce", "kishan", "background", "story"], "category": "real-world", "suggestions": []},
    {"question": "Walk me through your current role?", "answer": "Since October 2026, I have been Technical Product Manager at 4T Manufacturing. My work covers AI automation for inventory reports, tracking production-floor jobs by status and due date, consolidated Bills of Materials for client jobs, and gathering requirements directly with clients.", "keywords": ["current", "role", "work", "where", "walk", "working", "currently", "job", "4t", "position"], "category": "real-world", "suggestions": []},
    {"question": "What does your day to day look like?", "answer": "My typical day at 4T Manufacturing mixes product and operations. I gather client requirements, build AI automation for inventory reports, improve the ShopKeeper floor board tracking jobs by due date and status, and prepare consolidated BOMs so production has what it needs.", "keywords": ["daily", "work", "typical", "day", "routine", "describe", "current", "job", "spend", "of", "workday", "as", "tpm"], "category": "real-world", "suggestions": []},
    {"question": "Why move from QA into product?", "answer": "QA taught me how products fail, where users get stuck, and what quality really costs. Product work lets me use that view earlier, shaping requirements and priorities before build starts. At 4T Manufacturing I now turn client and floor needs into shipped tools.", "keywords": ["why", "product", "career", "change", "qa", "move", "switch", "careers", "management", "testing", "planned"], "category": "real-world", "suggestions": []},
    {"question": "What kind of role are you looking for?", "answer": "I am focused on Technical Product Manager, Product Owner, and Technical Program Manager work. My strength is sitting between clients, engineering, and quality, turning unclear needs into clear requirements, priorities, and shipped product.", "keywords": ["looking", "next", "role", "target", "of", "job", "roles", "product", "owner"], "category": "real-world", "suggestions": []},
    {"question": "How many years of experience do you have?", "answer": "About seven years across QA automation, software testing, and now technical product management. I have worked at Quantiphi, iSchoolConnect, UL Solutions, and Prudential, and since October 2026 I have been Technical Product Manager at 4T Manufacturing.", "keywords": ["years", "experience", "summary", "of", "working", "tech", "qa"], "category": "real-world", "suggestions": []},
    {"question": "What work are you most proud of?", "answer": "I am proud of work that changed release speed and confidence. At iSchoolConnect, releases moved from biweekly to weekly for a platform serving 500K+ students. At Quantiphi, I helped cut regression cycle time by 40%. At Prudential, regression coverage reached around 85%.", "keywords": ["biggest", "achievement", "proud", "of", "work", "youve", "shipped", "proudest", "moment", "standout", "win"], "category": "real-world", "suggestions": []},
    {"question": "What measurable impact have you had?", "answer": "Confirmed results include around 85% regression coverage at Prudential, a 40% regression-cycle cut at Quantiphi, and biweekly to weekly releases at iSchoolConnect on a platform serving 500K+ students. I only claim numbers I can stand behind.", "keywords": ["measurable", "result", "impact", "numbers", "metrics", "work", "results", "drive", "quantifiable", "achievements"], "category": "real-world", "suggestions": []},
    {"question": "What did you do at Prudential?", "answer": "At Prudential, from July 2025 to August 2026, I was a Software Engineer in Test. I built and maintained automated regression coverage reaching around 85%, and mentored 3 junior QA engineers through code reviews, pair-testing, and shift-left practices.", "keywords": ["prudential", "role", "experience", "working", "build"], "category": "real-world", "suggestions": []},
    {"question": "What did you do at iSchoolConnect?", "answer": "At iSchoolConnect I was Product Quality Specialist II and coordinated a 6-person QA team for a platform serving 500K+ students. I worked on test planning, regression, triage, and release readiness, helping releases move from biweekly to weekly.", "keywords": ["ischoolconnect", "role", "impact", "platform"], "category": "real-world", "suggestions": []},
    {"question": "What did you do at Quantiphi?", "answer": "At Quantiphi I was a Quality Analyst. I built automation from 0 to 120+ tests, helped cut regression cycle time by 40%, and found 80+ pre-launch defects across product lines before production releases.", "keywords": ["quantiphi", "days", "work", "automate", "early", "career", "experience"], "category": "real-world", "suggestions": []},
    {"question": "What did you do at UL Solutions?", "answer": "At UL Solutions I was a QA and Automation Engineer from July 2024 to June 2025. My work included automation and reporting improvements, including cutting reporting turnaround from 3 days to about 4 hours.", "keywords": ["ul", "solutions", "role", "of", "testing", "reporting", "work"], "category": "real-world", "suggestions": []},
    {"question": "Have you managed a team?", "answer": "I have not held a formal manager title. I mentored 3 junior QA engineers at Prudential and coordinated a 6-person QA team at iSchoolConnect through test planning, regression, triage, and release readiness.", "keywords": ["manage", "team", "leadership", "managed", "people", "experience", "mentored", "anyone", "lead", "reported"], "category": "real-world", "suggestions": []},
    {"question": "How do you work with stakeholders and clients?", "answer": "I gather requirements directly, clarify the real problem behind the request, and turn it into priorities engineering can build. At 4T Manufacturing I work with clients on requirements and day-to-day assistance for manufacturing jobs and tools.", "keywords": ["stakeholder", "client", "requirements", "work", "stakeholders", "clients", "gather", "clientfacing", "experience", "management", "style", "handle", "unclear"], "category": "real-world", "suggestions": []},
    {"question": "What was a hard problem you solved?", "answer": "A recurring hard problem is release confidence under time pressure. My approach is risk-based testing across UI, API, database, and integration points, so the highest-risk paths get covered first and release decisions are based on evidence, not hope.", "keywords": ["hardest", "problem", "challenge", "difficult", "project", "hard", "solved", "biggest", "work", "bug", "release", "handle", "tight", "deadlines"], "category": "real-world", "suggestions": []},
    {"question": "What tools and technologies do you use?", "answer": "My core stack is Playwright with TypeScript, Python, SQL, Selenium, and Cypress. I also work with REST and GraphQL API testing, AWS, Docker, Jenkins, GitHub Actions, and Jira. JavaScript and TypeScript experience is 4 years.", "keywords": ["skills", "tech", "stack", "tools", "technologies", "use", "languages", "code", "strongest", "technically"], "category": "real-world", "suggestions": []},
    {"question": "Do you know Playwright?", "answer": "Yes. Playwright with TypeScript is a core part of my automation work, alongside Python, SQL, Selenium, Cypress, and REST and GraphQL API testing. My JavaScript and TypeScript experience is 4 years.", "keywords": ["playwright", "know", "experience", "typescript", "built", "frameworks", "selenium", "one"], "category": "real-world", "suggestions": []},
    {"question": "How do you test APIs?", "answer": "I test APIs for status, schema, data correctness, error handling, and end-to-end flow with the UI and database. My API testing work covers REST and GraphQL, as part of risk-based coverage across UI, API, database, and integration points.", "keywords": ["api", "testing", "rest", "graphql", "test", "apis", "experience", "approach", "backend", "services", "validate", "responses"], "category": "real-world", "suggestions": []},
    {"question": "Do you have CI/CD experience?", "answer": "Yes. My confirmed stack includes Jenkins, GitHub Actions, Docker, and AWS, alongside Playwright, TypeScript, Python, SQL, Selenium, and Cypress. I use pipelines to keep regression feedback fast and release decisions evidence based.", "keywords": ["ci", "cd", "jenkins", "github", "actions", "docker", "cicd", "experience", "pipelines", "used", "run", "tests"], "category": "real-world", "suggestions": []},
    {"question": "Do you do mobile testing with Appium?", "answer": "I do not claim Appium experience. My confirmed strength is web and API automation with Playwright, TypeScript, Python, SQL, Selenium, and Cypress, plus risk-based testing across UI, API, database, and integration points.", "keywords": ["mobile", "testing", "appium", "automation", "experience", "tested", "apps", "ios", "android"], "category": "real-world", "suggestions": []},
    {"question": "What AI experience do you have?", "answer": "At 4T Manufacturing I build AI automation for inventory reports. My portfolio also includes an AI Test Generator and this assistant, which answers from my portfolio facts using keyword matching first, then an in-browser model when available.", "keywords": ["ai", "experience", "llm", "machine", "learning", "worked", "llms", "projects", "using", "work", "background"], "category": "real-world", "suggestions": []},
    {"question": "What product skills do you bring?", "answer": "I bring requirement gathering, prioritization, release readiness, and quality thinking from about seven years in QA. At 4T Manufacturing I turn client and production-floor needs into dashboards, reports, and consolidated Bills of Materials.", "keywords": ["product", "skills", "roadmap", "prioritization", "bring", "prioritize", "management", "decide", "build", "experience"], "category": "real-world", "suggestions": []},
    {"question": "What projects have you built?", "answer": "My Work page features seven projects, including Test Runner Playground, Visual Regression Lab, AI Test Generator, this AI Portfolio Assistant, SQL Analytics Workbench, Event-Stream Playground, and Release Readiness Dashboard. Each card links to a live demo and code.", "keywords": ["projects", "portfolio", "built", "outside", "work", "side"], "category": "real-world", "suggestions": []},
    {"question": "Can I try your projects?", "answer": "Yes. The projects on my Work page have live demos you can open in the browser. Each project card links to its demo and its code, so you can try the tool and inspect how it was built.", "keywords": ["live", "demo", "try", "projects", "demos", "links", "play", "tools"], "category": "real-world", "suggestions": []},
    {"question": "Where is your GitHub?", "answer": "My GitHub is linked from this site, and each Work page project card links to its code and live demo. Start with the AI Portfolio Assistant, AI Test Generator, Test Runner Playground, SQL Analytics Workbench, and Visual Regression Lab.", "keywords": ["github", "where", "profile", "link", "code", "username", "source"], "category": "real-world", "suggestions": []},
    {"question": "Which project should I look at first?", "answer": "Start with this AI Portfolio Assistant if you want product and AI thinking, the AI Test Generator for QA automation, and the Release Readiness Dashboard for release decision making. All three have live demos on my Work page.", "keywords": ["project", "where", "review", "impressive", "build"], "category": "real-world", "suggestions": []},
    {"question": "Have you published research?", "answer": "Yes. My Experience page lists five verified publications, including Methods for Sentiment Analysis: A Literature Study, published at VIVA-Tech in October 2018 with Shiv Dhar, Suyog Pednekar, and Ashwini Save.", "keywords": ["publications", "papers", "research", "published", "work", "conference"], "category": "real-world", "suggestions": []},
    {"question": "What is your education?", "answer": "I hold an MS in Computer Science from 2024, from North American University in Houston, Texas. My work since then spans QA automation, software testing, and technical product management at 4T Manufacturing.", "keywords": ["education", "degree", "masters", "where", "study", "educational", "background"], "category": "real-world", "suggestions": []},
    {"question": "Where are you based?", "answer": "I am based in California, USA. For role location, remote, hybrid, or onsite fit, please contact me at borad.kishan0@gmail.com or through LinkedIn and GitHub linked on this site.", "keywords": ["where", "based", "location", "live", "california", "state"], "category": "real-world", "suggestions": []},
    {"question": "How can I contact you?", "answer": "You can reach me at borad.kishan0@gmail.com, or on LinkedIn at linkedin.com/in/kishanborad27. GitHub is also linked on this site. Please include the role, location, and why you think it fits, and I will reply directly.", "keywords": ["contact", "email", "reach", "linkedin", "profile", "touch"], "category": "real-world", "suggestions": []},
    {"question": "Can I see your resume?", "answer": "Here is my combined Technical Product Manager and Product Owner master resume: https://kishanborad.github.io/ai-portfolio-assistant/Kishan_Borad_TPM-PO.pdf. It covers my role at 4T Manufacturing and about seven years in QA and product delivery. If the link does not open, email borad.kishan0@gmail.com and I will send the PDF.", "keywords": ["resume", "cv", "download", "link", "send", "where"], "category": "real-world", "suggestions": []},
    {"question": "When could you start?", "answer": "If everything goes well and the role meets expectations, I can start within 2 weeks from the final offer letter. I am currently Technical Product Manager at 4T Manufacturing. For a specific timeline, contact borad.kishan0@gmail.com or linkedin.com/in/kishanborad27.", "keywords": ["availability", "date", "notice", "period", "soon", "join", "available", "immediately"], "category": "real-world", "suggestions": []},
    {"question": "Are you open to remote, hybrid, or onsite?", "answer": "Location fit depends on the role. I am based in California, USA. Please contact me at borad.kishan0@gmail.com or on LinkedIn with the role location and work model, and I will confirm directly.", "keywords": ["remote", "hybrid", "onsite", "ok", "work", "model", "preference", "come", "office", "experience"], "category": "real-world", "suggestions": []},
    {"question": "Would you relocate?", "answer": "I am open to relocate if the company offers a relocation fund apart from the salary. Please share the role and location at borad.kishan0@gmail.com or linkedin.com/in/kishanborad27, and I will confirm fit for that move.", "keywords": ["relocate", "relocation", "possible", "move", "role", "location", "constraints"], "category": "real-world", "suggestions": []},
    {"question": "What are your salary expectations?", "answer": "I do not publish salary expectations here. Please share the role, level, location, and range at borad.kishan0@gmail.com or on LinkedIn, and I will respond directly.", "keywords": ["salary", "compensation", "pay", "range", "expectations", "expected", "ctc", "looking", "role"], "category": "real-world", "suggestions": []},
    {"question": "What is your phone number?", "answer": "I do not publish my phone number here. Please email borad.kishan0@gmail.com or message me on LinkedIn or GitHub, and I will share the best next step directly.", "keywords": ["phone", "number", "call", "reach", "contact"], "category": "real-world", "suggestions": []},
    {"question": "Will you need sponsorship?", "answer": "I will be needing sponsorship in the future, but not immediately. I am legally authorised to work in the US now. For a specific role, please contact borad.kishan0@gmail.com or linkedin.com/in/kishanborad27 and we can discuss timing clearly.", "keywords": ["sponsorship", "visa", "work", "authorization", "need", "authorized", "us", "status", "require", "h1b"], "category": "real-world", "suggestions": []},
    {"question": "Why should we hire you?", "answer": "I combine product thinking with about seven years of QA depth. I find risk early, clarify requirements with clients, and ship practical tools. Results include around 85% regression coverage, 40% faster regression cycles, and weekly releases for 500K+ students.", "keywords": ["why", "hire", "strengths", "makes", "fit", "candidates", "bring", "team"], "category": "real-world", "suggestions": []},
    {"question": "What are you working on improving?", "answer": "I learn by building. I follow conference talks and open-source repos, and when I want to understand a tool deeply I build a small project with it. My portfolio playgrounds exist because I wanted to understand things well enough to teach them.", "keywords": ["weakness", "improve", "growth", "area", "working", "improving", "areas", "learning", "where", "better"], "category": "real-world", "suggestions": []},
    {"question": "How does this assistant work, and is it private?", "answer": "This assistant matches keywords to known answers first, then uses an in-browser model, Phi-3 or Qwen2 depending on your device, answering from my portfolio facts. Questions are logged anonymously to improve answers. No phone or home address is shared.", "keywords": ["assistant", "works", "chatbot", "privacy", "work", "private", "ai", "scripted", "bot", "questions", "stored", "model", "powers"], "category": "real-world", "suggestions": []},
    {"question": "What tools did you use at Prudential?", "answer": "At Prudential I used Playwright with TypeScript for the test framework, Python scripts to generate and seed test data, and SQL against account and policy databases. Tests ran in Docker containers on AWS test environments, with Claude and GitHub Copilot helping draft test cases.", "keywords": ["tools", "prudential", "stack", "docker", "aws"], "category": "resume", "suggestions": []},
    {"question": "Tell me about the SAR automation.", "answer": "At UL Solutions I automated SAR wireless certification testing across about 50 devices per week in an accredited compliance lab, standardizing manual spreadsheet tracking. That was part of my QA and Automation Engineer role from July 2024 to June 2025.", "keywords": ["sar", "automation", "wireless", "certification", "devices"], "category": "resume", "suggestions": []},
    {"question": "How many concurrent users did you simulate in load testing at iSchoolConnect?", "answer": "At iSchoolConnect I ran JMeter load tests simulating 10,000+ concurrent users. Fixes from those tests cut page load times about 35% under peak traffic, on a platform serving 500K+ students.", "keywords": ["concurrent", "users", "load", "jmeter", "simulate"], "category": "resume", "suggestions": []},
    {"question": "Does the Test Runner Playground check accessibility?", "answer": "Yes. The Test Runner Playground includes an accessibility scanner powered by axe-core, alongside 12 pre-written tests, downloadable HTML reports, and video recordings. You write Playwright-style tests against a demo shop and watch each step execute live.", "keywords": ["accessibility", "runner", "axe-core", "check", "playground"], "category": "projects", "suggestions": []},
    {"question": "What scenarios does the Event-Stream Playground cover?", "answer": "The Event-Stream Playground has four preset scenarios demonstrating partition lag, crash and rebalance, and retry and dead-letter queue behavior. Live charts show throughput, lag, offsets, and retry depth while you publish bursts, pause consumers, or kill a service.", "keywords": ["scenarios", "event-stream", "preset", "lag", "kafka"], "category": "projects", "suggestions": []},
    {"question": "Which LLM providers does Kanha support?", "answer": "Kanha integrates 7 LLM providers: Anthropic, Google, Groq, HuggingFace, Ollama, OpenAI, and OpenRouter. It also has voice services, a search service, and conversation and memory stores inside a desktop-style assistant interface.", "keywords": ["providers", "kanha", "llm", "anthropic", "openai"], "category": "projects", "suggestions": []},
    {"question": "What can AI Document Intelligence export?", "answer": "AI Document Intelligence exports results as JSON, annotated text, and zip archives. The OCR, named entity recognition, and document classification steps all run entirely in the browser, with zero backend.", "keywords": ["export", "document", "json", "zip", "annotated"], "category": "projects", "suggestions": []},
    {"question": "What did you automate at UL Solutions?", "answer": "At UL Solutions I built Python and SQL automation pipelines for regulatory compliance data workflows, replacing roughly 50 hours a week of manual processing. I also automated SAR wireless certification testing across about 50 devices per week, and built reporting tooling that cut audit report turnaround from 3 days to about 4 hours.", "keywords": ["automate", "automated", "automation", "ul", "pipelines", "compliance", "solutions"], "category": "resume", "suggestions": []},
    {"question": "What does the visual regression tool do?", "answer": "The Visual Regression Lab compares two builds of the same UI pixel by pixel. Baseline and candidate render in hidden iframes, capture to canvas, and a Python diff engine (PIL/Pillow via Pyodide) produces a highlighted diff with a pass/fail gate. You can tune thresholds and draw ignore regions.", "keywords": ["visual", "regression", "tool", "pixel", "compare"], "category": "projects", "suggestions": []},
    {"question": "What is ZARVIS?", "answer": "ZARVIS is Kanha, my desktop-style AI assistant web app, with a boot sequence, desktop, window manager, dock, and app registry. It integrates 7 LLM providers and has voice services, search, and conversation and memory stores. It is not one of the seven projects featured on my portfolio site.", "keywords": ["zarvis", "kanha", "desktop", "assistant"], "category": "projects", "suggestions": []},
    {"question": "Tell me about the document intelligence project.", "answer": "AI Document Intelligence is a browser-based document intelligence wizard that runs OCR, named entity recognition, and document classification entirely in the browser, with zero backend. OCR uses a Tesseract worker, entity recognition a Transformers.js worker, and results export as JSON, annotated text, and zip archives.", "keywords": ["document", "intelligence", "wizard", "ocr", "project"], "category": "projects", "suggestions": []},
    {"question": "What is the sentiment analysis project?", "answer": "It is a sentiment analysis system combining a Morphological Sentence Pattern (MSP) model with a convolutional neural network, with a FastAPI backend (TensorFlow, NLTK) and a Next.js frontend. It supports batch processing and part-of-speech tagging, and it is my oldest public project, from June 2025.", "keywords": ["sentiment", "analysis", "project", "msp", "cnn"], "category": "projects", "suggestions": []},
    {"question": "What AI projects have you built?", "answer": "My AI projects include this AI Portfolio Assistant and the AI Test Generator, both running language models in the browser, Kanha, which connects to 7 LLM providers, AI Document Intelligence, which uses Transformers.js for entity recognition, and the sentiment analysis system combining an MSP model with a neural network.", "keywords": ["ai", "projects", "built", "llm", "models"], "category": "projects", "suggestions": []},
    {"question": "How do you handle flaky tests?", "answer": "Tests must be deterministic. If a test flakes, I fix the root cause rather than retry and move on, because flake usually signals a timing, data, or environment problem in the test infrastructure. I treat slow, flaky, or hard-to-understand tests as bugs in that infrastructure.", "keywords": ["flaky", "handle", "deterministic", "retry", "flake"], "category": "philosophy", "suggestions": []},
    {"question": "Tell me more.", "answer": "Happy to go deeper. Tell me which thread you want more on: a role (4T Manufacturing, Prudential, UL Solutions, iSchoolConnect, Quantiphi), a project (the assistant, test generator, test runner, visual regression, SQL workbench, event stream, Kanha, document intelligence, bug hunt, sentiment analysis), my stack, publications, or working style.", "keywords": ["more", "deeper"], "category": "personality", "suggestions": []},
    {"question": "List your publications.", "answer": "My Experience page lists five publications: Methods for Sentiment Analysis: A Literature Study (VIVA-Tech, October 2018); Sentiment Analysis Using Neural Network: A New Approach (IEEE); An Analysis of Decision Tree Pre-processing Techniques for Data Mining (IJARIIT); Quantum Computing: An Ability to Change the World; and Augmented Reality: A New Phase of Reality (both TECH-NEXT).", "keywords": ["list", "publications", "published", "papers"], "category": "resume", "suggestions": []},
    {"question": "Tell me about JMeter at iSchoolConnect.", "answer": "At iSchoolConnect I ran JMeter load tests simulating 10,000+ concurrent users, and fixes from those tests cut page load times about 35% under peak traffic. That was on a platform serving 500K+ students, where I also built Selenium and Cypress automation.", "keywords": ["jmeter", "ischoolconnect", "load", "concurrent"], "category": "resume", "suggestions": []},
    {"question": "How accurate are your answers?", "answer": "My answers are grounded in a fixed knowledge base of verified material about my background, projects, tools, and numbers, with exact answers matched first. I am still a small in-browser assistant, so verify anything that matters for a hiring decision directly with me.", "keywords": ["accurate", "accuracy", "trust", "verify"], "category": "personality", "suggestions": []},
    {"question": "Does the Test Runner Playground run real Playwright?", "answer": "It runs Playwright-style tests, not a full Playwright runtime. The editor supports Playwright locator syntax, and the execution engine interprets each step against an iframe-sandboxed demo shop, streaming highlights, assertion results, and a full HTML report back to the page.", "keywords": ["real", "playwright", "runner", "execute"], "category": "projects", "suggestions": []},
    {"question": "Does the Visual Regression Lab work with CI?", "answer": "Yes. The Visual Regression Lab auto-generates ready-to-use Docker and GitHub Actions configurations for CI, alongside its pixel-by-pixel diff, threshold and mismatch gate, ignore regions, and pass/fail result, so visual checks can run in a pipeline.", "keywords": ["ci", "visual", "regression", "github", "actions", "docker"], "category": "projects", "suggestions": []},
    {"question": "How do I build topologies in the Event-Stream Playground?", "answer": "You can build Event-Stream topologies three ways: visually on the canvas, by writing Python or JavaScript code, or through a deploy view that generates Docker Compose files and Kafka CLI commands. Then publish bursts, pause consumers, and watch lag grow.", "keywords": ["topologies", "build", "event-stream", "kafka", "deploy"], "category": "projects", "suggestions": []},
    {"question": "How does the OCR work in AI Document Intelligence?", "answer": "OCR runs in the browser through a Tesseract worker, extracting text from the uploaded document with zero backend. A Transformers.js worker then runs named entity recognition, and the wizard finishes with document classification and JSON, annotated text, or zip exports.", "keywords": ["ocr", "tesseract", "document", "intelligence"], "category": "projects", "suggestions": []},
    {"question": "What scenarios does Bug Hunt Playground cover?", "answer": "Bug Hunt runs accessibility, functional, and visual probes against four demo scenarios: a health form, a metric board, a shop, and a travel blog. It shows bug lists, pins, tooltips, and a report card comparing manual and automated testing.", "keywords": ["scenarios", "bug", "hunt", "health", "shop"], "category": "projects", "suggestions": []},
    {"question": "Tell me about your Cypress experience.", "answer": "At iSchoolConnect I built the Selenium and Cypress automation framework on Page Object Model, with Postman API regression suites. That work moved releases from biweekly to weekly on a platform serving 500K+ students, alongside functional and API testing.", "keywords": ["cypress", "experience", "ischoolconnect", "selenium"], "category": "resume", "suggestions": []},
    {"question": "What coursework did you do in your master's?", "answer": "My coursework covered data structures, algorithms, operating systems, databases, and software engineering. I hold an MS in Computer Science from North American University in Houston, Texas, from 2024, and a Bachelor of Engineering in Computer Engineering from the University of Mumbai, 2018.", "keywords": ["coursework", "masters", "courses", "studied"], "category": "resume", "suggestions": []},
    {"question": "Have you mentored junior engineers?", "answer": "Yes. At Prudential I mentored 3 junior QA engineers through code reviews and pair-testing, and introduced shift-left practices on a 12-engineer squad. I was not a formal leader or manager; at iSchoolConnect I coordinated a 6-person QA team.", "keywords": ["mentored", "mentor", "junior", "engineers"], "category": "resume", "suggestions": []},
    {"question": "Hello again", "answer": "Hello again. Ask me about my experience at 4T Manufacturing, Prudential, UL Solutions, iSchoolConnect, or Quantiphi, my projects, my stack, or how to contact me, and I will answer from verified portfolio facts.", "keywords": ["hello", "again", "hi", "hey"], "category": "personality", "suggestions": []},
    {"question": "What roles are you targeting now?", "answer": "I am currently Technical Product Manager at 4T Manufacturing. My direction is product and delivery: Product Owner or Associate Product Manager, Scrum Master, and Associate Technical Program Manager roles, bringing about seven years of QA and delivery experience.", "keywords": ["roles", "targeting", "target", "looking"], "category": "resume", "suggestions": []},
    {"question": "What companies are on your resume?", "answer": "My resume covers 4T Manufacturing (Technical Product Manager since October 2026), Prudential Financial (Software Engineer in Test, July 2025 to August 2026), UL Solutions, iSchoolConnect, and Quantiphi. That is about seven years in QA automation and software development before the move into product delivery at 4T.", "keywords": ["companies", "resume", "employers", "worked", "career", "history"], "category": "resume", "suggestions": []},
    {"question": "What is your strongest technical skill?", "answer": "My strongest skill is bridging QA and development end to end: designing test strategy, building automation with Playwright and TypeScript, Python, and SQL, setting up CI pipelines, and building dashboards teams rely on. That range means I rarely wait on someone else to unblock the next step.", "keywords": ["strongest", "technical", "skill", "strength", "best"], "category": "personality", "suggestions": []},
    {"question": "What have you published?", "answer": "My Experience page lists five publications: Methods for Sentiment Analysis: A Literature Study (VIVA-Tech, October 2018); Sentiment Analysis Using Neural Network: A New Approach (IEEE); An Analysis of Decision Tree Pre-processing Techniques for Data Mining (IJARIIT); Quantum Computing: An Ability to Change the World; and Augmented Reality: A New Phase of Reality (both TECH-NEXT).", "keywords": ["published", "publications", "papers", "research", "list"], "category": "resume", "suggestions": []},
    {"question": "What information do you not share through the assistant?", "answer": "I do not share salary expectations, my phone number, or my home address through this assistant, and I do not claim unverified experience. For role, compensation, or location specifics, contact me on LinkedIn at linkedin.com/in/kishanborad27, on GitHub, or at borad.kishan0@gmail.com.", "keywords": ["boundaries", "salary", "phone", "address", "share", "private", "compensation"], "category": "personality", "suggestions": []},
    {"question": "What is your GitHub profile link?", "answer": "My GitHub profile is at github.com/kishanborad, with ten public repos including this AI Portfolio Assistant, the AI Test Generator, Test Runner Playground, SQL Analytics Workbench, and Visual Regression Lab. Each featured project links to its live demo and code from my Work page.", "keywords": ["github", "profile", "link", "repos", "code", "username"], "category": "personality", "suggestions": []},
    {"question": "What is your educational background?", "answer": "I hold an MS in Computer Science from North American University in Houston, Texas, from 2024, and a Bachelor of Engineering in Computer Engineering from the University of Mumbai, 2018. Coursework covered data structures, algorithms, operating systems, databases, and software engineering.", "keywords": ["education", "educational", "background", "degree", "masters", "bachelor", "university"], "category": "resume", "suggestions": []},
    {"question": "Are you currently employed?", "answer": "Yes. Since October 2026 I have been a Technical Product Manager at 4T Manufacturing, building AI automation for inventory reports, a ShopKeeper production-floor dashboard, and consolidated Bills of Materials for client jobs.", "keywords": ["currently", "employed", "employment", "working", "job", "now", "role"], "category": "resume", "suggestions": []},
    {"question": "What is your Mentoring and Coordination?", "answer": "At Prudential I mentored 3 junior QA engineers through code reviews and pair-testing. At iSchoolConnect I coordinated a 6-person QA team on a platform serving 500K+ students, covering test planning, regression, triage, and release readiness. Neither was a formal leader or manager title.", "keywords": ["mentoring", "coordination", "mentored", "junior", "team"], "category": "resume", "suggestions": []},
    {"question": "Tell me about AI Portfolio Assistant", "answer": "This chatbot is the AI Portfolio Assistant, a browser-based chatbot that answers questions about my experience, projects, and skills. It runs a small language model (Phi-3) entirely in your browser and grounds every answer in a fixed knowledge base about my background. Question text is logged server-side to improve answers; answers and IP addresses are not stored.", "keywords": ["chatbot", "ai", "portfolio", "assistant", "browser", "llm"], "category": "projects", "suggestions": []},
    {"question": "What is AI Portfolio Assistant?", "answer": "This chatbot is the AI Portfolio Assistant, a browser-based chatbot that answers questions about my experience, projects, and skills. It runs a small language model (Phi-3) entirely in your browser and grounds every answer in a fixed knowledge base about my background. Question text is logged server-side to improve answers; answers and IP addresses are not stored.", "keywords": ["chatbot", "ai", "portfolio", "assistant", "browser", "llm"], "category": "projects", "suggestions": []},
    {"question": "What is your favorite project?", "answer": "I do not name a favorite project here. For evidence, start with this AI Portfolio Assistant, which answers from verified facts in your browser, and the AI Test Generator, which writes and runs categorized tests and exports Playwright or Cypress code. Both are linked from my Work page.", "keywords": ["favorite", "favourite", "project", "proudest"], "category": "projects", "suggestions": []},
    {"question": "Which tool do you prefer: Playwright or Cypress?", "answer": "I do not state a tool preference here. Playwright with TypeScript is core to my recent automation work at Prudential, and I built Selenium and Cypress automation at iSchoolConnect. I choose based on the product, team, and release risk, not habit.", "keywords": ["prefer", "preference", "playwright", "cypress", "tool"], "category": "resume", "suggestions": []},
]


def _build_projects_overview(knowledge_dir: str) -> dict:
    """Build 'Show me your projects' FAQ from actual knowledge files."""
    projects_dir = os.path.join(knowledge_dir, "projects")
    titles: list[str] = []
    if not os.path.isdir(projects_dir):
        return {
            "question": "Show me your projects",
            "answer": "I have built interactive projects that run in the browser with no signup needed, each with a live demo and code linked from my Work page.",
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
        f"I have built {count} interactive projects that run in the browser "
        f"with no signup needed: {names}. Each one has a live demo and code "
        f"linked from my Work page."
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
    over = [
        f"{faq['question']} ({count_words(faq['answer'])} words)"
        for faq in faqs
        if count_words(faq["answer"]) > MAX_ANSWER_WORDS
    ]
    if over:
        raise ValueError(
            f"Answers over {MAX_ANSWER_WORDS} words: " + "; ".join(over)
        )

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
