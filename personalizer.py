"""OpenRouter copy generation (2 tones x 3 steps), the CASL footer, and reply
classification. Bodies keep a literal [CALENDLY_LINK] placeholder that sender.py
substitutes; the footer is appended by sender.py at send time."""
import time
import requests
import config

# Explicit opt-out language -> always classified unsubscribe, regardless of model.
OPTOUT_TERMS = ("unsubscribe", "unsub", "opt out", "opt-out", "remove me",
                "take me off", "stop emailing", "do not contact", "no thanks stop")


def call_openrouter(prompt, max_tokens=300, model_list=None):
    """Try models in order; one retry (3s) per model; raise if all fail."""
    headers = {
        "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
        "HTTP-Referer": "https://leadgen.local",
        "X-Title": "LeadGen",
        "Content-Type": "application/json",
    }
    models = model_list or config.OPENROUTER_MODELS
    for model in models:
        for attempt in (1, 2):
            try:
                r = requests.post(config.OPENROUTER_URL, headers=headers, timeout=60, json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": max_tokens,
                })
                r.raise_for_status()
                content = r.json()["choices"][0]["message"]["content"].strip()
                if content:
                    return content
            except Exception as e:
                print(f"[personalizer] {model} attempt {attempt} failed: {e}")
                if attempt == 1:
                    time.sleep(3)
    raise RuntimeError("[personalizer] all OpenRouter models failed")


def _tone_wrapper(tone):
    if tone == "personal":
        return (f"You are {config.GMAIL_SENDER_NAME}, a real web developer at "
                f"{config.BUSINESS_NAME} writing a genuine cold email from your "
                "own inbox. Sound like a real person: direct, warm, a little "
                "casual, short sentences, no buzzwords, no marketing speak. You "
                "noticed something specific and think you can genuinely help. "
                "This is a real business email from your company. Sign off with "
                "your first name only.")
    return (f"You are {config.PRIVATEMAIL_SENDER_NAME}, an outbound rep at the web "
            f"agency {config.BUSINESS_NAME}. Friendly and professional, not "
            "corporate. Lead with value, not features. Sound like a human who "
            "works at a company. Sign off with your full name and company.")


def _step_prompt(business_name, niche, city, has_website, pagespeed, step):
    if step == 1:
        if not has_website:
            hook = (f"{business_name} has no website, so people searching Google for a "
                    f"{niche} in {city} land on competitors instead.")
            angle = ("getting them found online so those searchers reach them instead "
                     "of a competitor")
        elif 0 < pagespeed < 50:
            hook = (f"{business_name}'s website scores {pagespeed}/100 on Google's mobile "
                    "speed test, and slow sites quietly lose visitors before they call.")
            angle = "a faster site that stops losing visitors before they ever reach out"
        else:
            hook = (f"{business_name} has a website, but most people who need a {niche} "
                    f"in {city} look at it before they ever call — so small changes to how "
                    "it answers their questions turn more of those visitors into booked "
                    "clients. Do not claim their site is slow, broken, or bad, and do not "
                    "cite a speed score or any number you were not given.")
            angle = "turning more of their existing website visitors into booked clients"
        return (
            f"Write a cold intro email to {business_name}, a {niche} in {city}.\n"
            f"Situation: {hook}\n"
            "Structure, kept tight:\n"
            "(1) FIRST line: name ONE specific, real thing about them taken only from the "
            "website facts below — a practice area, specialty, service, or how they "
            "describe themselves — so the email is unmistakably written for them and could "
            "not be sent to anyone else.\n"
            f"(2) ONE sentence linking that to a concrete result they'd want: {angle}.\n"
            "(3) Close with a single low-friction question that invites a quick reply — "
            "whether they're open to a couple of specific ideas, or if it's worth a short "
            "chat. Do NOT paste any link, URL, or calendar, and do NOT ask them to book "
            "anything yet — you just want a reply.\n"
            "Under 75 words. Warm, confident, specific — never salesy, never desperate, no "
            "flattery padding, no 'I hope this finds you well'. Do NOT describe their "
            "website's design, layout, buttons, or speed, and do NOT state years in "
            "business, review counts, awards, or any number unless it appears verbatim in "
            "the facts.\n"
            "Subject: lowercase, no exclamation marks, 3 to 6 words, specific to them and "
            "their actual work — never generic like 'quick question' or 'your business'.")
    if step == 2:
        return (
            f"Write a brief follow-up to {business_name}, a {niche} in {city}. You emailed "
            "once last week and got no reply — assume they're simply busy, not "
            "uninterested, and stay light about it. Add ONE fresh, specific, useful angle: "
            "a concrete quick win for a firm like theirs, or what similar "
            f"{niche} practices in {city} are doing to win more clients online. Reference "
            "their actual specialty from the facts below so it never reads as a blast. "
            "Under 50 words. End with one easy yes/no question that invites a reply. Do "
            "NOT include any link, URL, or calendar.")
    return (
        f"Write a friendly breakup email to {business_name}. Under 45 words. Say this "
        "is your last note, no pressure, the door stays open, and leave a light nudge "
        "of what they're missing. No links, no CTA.")


def _parse(raw):
    subject, body = "", raw
    if "\n\n" in raw:
        head, rest = raw.split("\n\n", 1)
        if head.lower().startswith("subject:"):
            subject = head.split(":", 1)[1].strip()
            body = rest
    if not subject:
        first = raw.splitlines()[0] if raw.strip() else ""
        if first.lower().startswith("subject:"):
            subject = first.split(":", 1)[1].strip()
            body = raw.split("\n", 1)[1] if "\n" in raw else ""
    body = body.strip()
    if body.lower().startswith("body:"):
        body = body.split(":", 1)[1].strip()
    if not subject:
        subject = "quick question"
    return {"subject": subject.strip(), "body": body}


def generate_email(business_name, niche, city, has_website, pagespeed, step, tone, context=""):
    """Return {'subject', 'body'}; body keeps [CALENDLY_LINK] for steps 1-2.
    `context` is real website text used to ground personalization (never invented)."""
    facts = (context or "").strip() or "(no website content available)"
    ctx_block = ("\n\nReal facts from their website — reference at least one specific, "
                 "true detail from here; never contradict or go beyond them; if none "
                 "are available, stay general and invent nothing:\n" + facts)
    constraints = ("\n\nRules: Use only the facts given. Do NOT invent or guess a "
                   "contact person's name, statistics, prices, results, client names, "
                   "years in business, review counts, or any claim about their "
                   "website's design or performance. Greet with the business name or "
                   "'Hi there' — never a personal name you were not given. Plain text "
                   "only, no markdown, no placeholders like [Name].")
    prompt = (_tone_wrapper(tone) + "\n\n" + _step_prompt(
        business_name, niche, city, has_website, pagespeed, step) + ctx_block +
        constraints + "\n\nReturn exactly:\nSubject: <subject>\n\n<body>")
    raw = call_openrouter(prompt, max_tokens=340)
    return _parse(raw)


def build_footer(sender):
    """CASL-required footer: identity + physical address + unsubscribe."""
    name = config.GMAIL_SENDER_NAME if sender == "gmail" else config.PRIVATEMAIL_SENDER_NAME
    return ("\n\n--\n"
            f"{name}, {config.BUSINESS_NAME}\n"
            f"{config.BUSINESS_MAILING_ADDRESS}\n"
            f"Not interested? Reply \"unsubscribe\" or email "
            f"{config.UNSUBSCRIBE_EMAIL} and I'll remove you for good.")


def classify_reply(body):
    """Return one of positive/negative/question/unsubscribe."""
    low = (body or "").lower()
    if any(t in low for t in OPTOUT_TERMS):
        return "unsubscribe"
    prompt = ("Classify this cold-email reply into exactly one word: positive, "
              "negative, question, or unsubscribe. positive = interested or wants "
              "to talk. negative = not interested. question = asking something "
              "before deciding. unsubscribe = wants to be removed.\n\n"
              f"Reply:\n{body}\n\nOne word:")
    try:
        out = call_openrouter(prompt, max_tokens=5,
                              model_list=[config.OPENROUTER_CLASSIFY_MODEL] + config.OPENROUTER_MODELS)
        for label in ("positive", "negative", "unsubscribe", "question"):
            if label in out.lower():
                return label
    except Exception as e:
        print(f"[personalizer] classify failed: {e}")
    return "question"  # safe default -> manual review


if __name__ == "__main__":
    print(classify_reply("please remove me from your list"))
    print(classify_reply("sure, sounds interesting - when are you free?"))
