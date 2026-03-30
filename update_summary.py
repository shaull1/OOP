"""
update_summary.py
Fetches the professor's GitHub repo, reads all Java files,
calls Claude API with a rich educational prompt,
and updates design_patterns_summary.html
"""

import os, re, json, requests
import anthropic

PROFESSOR_REPO   = "Design-Patterns-Ariel/Design-Patterns_2026B"
HTML_FILE        = "design_patterns_summary.html"
GITHUB_API       = "https://api.github.com"
RAW_BASE         = "https://raw.githubusercontent.com"

# ── 1. Fetch full file tree from professor's repo ──────────────────────────

def get_tree():
    url = f"{GITHUB_API}/repos/{PROFESSOR_REPO}/git/trees/main?recursive=1"
    r = requests.get(url, headers={"Accept": "application/vnd.github+json"})
    r.raise_for_status()
    return r.json().get("tree", [])

def get_raw(path):
    url = f"{RAW_BASE}/{PROFESSOR_REPO}/main/{path}"
    r = requests.get(url)
    return r.text if r.status_code == 200 else ""

# ── 2. Collect all Java files grouped by week ─────────────────────────────

def collect_weeks(tree):
    weeks = {}
    for item in tree:
        path = item["path"]
        if not path.endswith(".java"):
            continue
        parts = path.split("/")
        if len(parts) < 2:
            continue
        folder = parts[-2]          # e.g. "Week03"
        filename = parts[-1]
        if not re.match(r"Week\d+", folder, re.IGNORECASE):
            continue
        if folder not in weeks:
            weeks[folder] = {}
        weeks[folder][filename] = get_raw(path)
    return dict(sorted(weeks.items()))

# ── 3. Read current HTML to know which weeks already exist ────────────────

def existing_weeks(html):
    return set(re.findall(r'id="(week\d+)"', html, re.IGNORECASE))

# ── 4. Build the prompt for Claude ────────────────────────────────────────

def build_prompt(week_name, files_dict, prev_weeks_summary):
    files_text = ""
    for fname, content in files_dict.items():
        files_text += f"\n### {fname}\n```java\n{content}\n```\n"

    return f"""You are an expert Java instructor writing a study summary for university students in Hebrew.

## Task
Analyze the Java source files from **{week_name}** of a Design Patterns course and produce a complete HTML card to insert into an existing summary page.

## Previous weeks covered
{prev_weeks_summary if prev_weeks_summary else "This is the first week."}

## This week's Java files
{files_text}

## What to produce
Return ONLY a raw HTML `<div class="week-card open" id="{week_name.lower()}">` block.
Do NOT include ```html fences, do NOT include any explanation outside the HTML.

The card must follow this EXACT structure (copy the CSS classes faithfully):

```
<div class="week-card open" id="weekNN">
  <div class="week-header" onclick="toggleWeek('weekNN')">
    <div class="week-num">NN</div>
    <div class="week-info">
      <h2>[Pattern name in Hebrew]</h2>
      <div class="week-sub">[One line description in Hebrew]</div>
    </div>
    <div class="week-tags">
      <span class="pill pill-creational|pill-structural|pill-behavioral">[Category]</span>
    </div>
    <span class="chevron">▼</span>
  </div>
  <div class="week-body">
    <!-- 4 tabs: סקירה / קבצים / קוד מרכזי / דיאגרמה -->
    ...
  </div>
</div>
```

### Tab: סקירה (overview)
- What problem does this pattern solve? (Hebrew, 2-3 paragraphs)
- 3 key-point cards (.kp) with icon, title, explanation
- At least 1 .callout-warn (the problem) and 1 .callout-good (the solution)
- Comparison to previous weeks if relevant

### Tab: קבצים (files)
- A .file-table showing each Java file, its role, and whether it's part of the problem or solution

### Tab: קוד מרכזי (code)
- The most important methods/classes with syntax highlighting using these spans:
  .kw (keywords), .ty (types), .fn (function names), .st (strings), .cm (comments), .nu (numbers)
- Hebrew comments explaining each important line

### Tab: דיאגרמה (UML)
- An ASCII/HTML UML class diagram inside a .uml div
- Show relationships between classes with arrows

### Guidelines
- Write everything in Hebrew (class names, method names stay in English/Java)
- Be a real teacher: explain WHY this pattern exists, not just WHAT it does
- Point out what changed compared to previous weeks
- Highlight common mistakes students make
- Keep the exact same dark-theme CSS variables and class names as the existing page
"""

# ── 5. Call Claude API ────────────────────────────────────────────────────

def call_claude(prompt):
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    message = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=8192,
        messages=[{"role": "user", "content": prompt}]
    )
    return message.content[0].text

# ── 6. Insert new week card into HTML ─────────────────────────────────────

def insert_week_card(html, new_card, week_name):
    # Insert before the progress section
    marker = '<!-- ══════════ PROGRESS / COMING SOON ══════════ -->'
    if marker in html:
        html = html.replace(marker, new_card + "\n\n  " + marker)
    else:
        # fallback: insert before closing </div><!--/container-->
        html = html.replace('</div><!-- /container -->', new_card + '\n</div><!-- /container -->')
    return html

def update_stats(html, weeks):
    n_weeks = len(weeks)
    # Count java files
    n_files = sum(len(f) for f in weeks.values())
    html = re.sub(r'(<div class="num">)\d+(</div>\s*<div class="label">שבועות)',
                  rf'\g<1>{n_weeks}\2', html)
    html = re.sub(r'(<div class="num">)\d+(</div>\s*<div class="label">קבצי Java)',
                  rf'\g<1>{n_files}\2', html)
    # Update footer
    latest = sorted(weeks.keys())[-1]
    num = re.search(r'\d+', latest).group()
    html = re.sub(r'מעודכן לפי שבוע \d+', f'מעודכן לפי שבוע {int(num)}', html)
    return html

# ── 7. Main ───────────────────────────────────────────────────────────────

def main():
    print("Fetching professor's repo tree...")
    tree = get_tree()

    print("Collecting Java files by week...")
    all_weeks = collect_weeks(tree)
    print(f"Found weeks: {list(all_weeks.keys())}")

    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html = f.read()

    done = existing_weeks(html)
    print(f"Already documented: {done}")

    prev_summary = "Week 01: Singleton problem intro (Db/Shared). Week 02: Full Singleton pattern (Logger)."
    updated = False

    for week_name, files in all_weeks.items():
        week_id = week_name.lower().replace("week0", "week").replace("week", "week0")
        # normalize: Week03 -> week03
        week_id_norm = "week" + re.search(r'\d+', week_name).group().zfill(2)

        if week_id_norm in done:
            print(f"Skipping {week_name} — already in HTML")
            continue

        print(f"Generating summary for {week_name}...")
        prompt   = build_prompt(week_name, files, prev_summary)
        new_card = call_claude(prompt)

        # Strip accidental markdown fences
        new_card = re.sub(r'^```html?\n?', '', new_card.strip())
        new_card = re.sub(r'\n?```$', '', new_card.strip())

        html = insert_week_card(html, new_card, week_name)
        prev_summary += f" {week_name}: {files.keys()}"
        updated = True
        print(f"✅ {week_name} added.")

    if updated:
        html = update_stats(html, all_weeks)
        with open(HTML_FILE, "w", encoding="utf-8") as f:
            f.write(html)
        print("HTML file updated successfully.")
    else:
        print("No new weeks found. Nothing to update.")

if __name__ == "__main__":
    main()
