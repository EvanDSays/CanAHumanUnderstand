#!/usr/bin/env python3
"""
SailPoint Entitlement Description Clarity Scorer

Reads a CSV of entitlement descriptions and scores each one for clarity,
helping asset owners write descriptions that non-technical approvers can
understand. Batches descriptions into single API calls to minimize cost.
"""

import argparse
import csv
import json
import os
import sys
import time


def parse_args():
    parser = argparse.ArgumentParser(
        description="Score SailPoint entitlement descriptions for clarity. "
        "Outputs a scored CSV and a console summary.",
    )
    parser.add_argument(
        "--api-key",
        required=True,
        help="Anthropic API key",
    )
    parser.add_argument(
        "--input",
        required=True,
        dest="input_file",
        help="Path to input CSV file containing entitlement descriptions",
    )
    parser.add_argument(
        "--output",
        dest="output_file",
        default=None,
        help="Path to output CSV file (default: scored_<input_filename>.csv)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=20,
        help="Number of descriptions per API call (default: 20)",
    )
    parser.add_argument(
        "--model",
        default="claude-sonnet-4-5-20250929",
        help="Anthropic model to use (default: claude-sonnet-4-5-20250929)",
    )
    parser.add_argument(
        "--column",
        default=None,
        help="Name of the column containing entitlement descriptions. "
        "If not specified, the tool will try to auto-detect it.",
    )
    return parser.parse_args()


# ---------------------------------------------------------------------------
# CSV helpers
# ---------------------------------------------------------------------------

DESCRIPTION_COLUMN_CANDIDATES = [
    "description",
    "entitlement_description",
    "entitlement description",
    "desc",
    "access_description",
    "access description",
    "role_description",
    "role description",
    "detail",
    "details",
    "summary",
    "name",
    "entitlement_name",
    "entitlement name",
    "entitlement",
]


def detect_description_column(headers):
    """Return the header name that most likely contains the entitlement description."""
    lower_headers = {h.strip().lower(): h for h in headers}
    for candidate in DESCRIPTION_COLUMN_CANDIDATES:
        if candidate in lower_headers:
            return lower_headers[candidate]
    return None


def read_input_csv(path):
    """Read the CSV and return (headers, rows) where rows is a list of dicts."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames
        if not headers:
            print("Error: CSV file has no headers.")
            sys.exit(1)
        rows = list(reader)
    return headers, rows


# ---------------------------------------------------------------------------
# API interaction
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are an expert at evaluating whether access-request descriptions in an \
identity governance system (like SailPoint) are understandable by a \
non-technical manager or executive who must approve the request.

You will receive a JSON array of objects, each with an "id" and a "description".

For EACH item, return a JSON object with:
- "id": the same id you received
- "score": integer 1-10 (1 = completely cryptic, 10 = perfectly clear to a non-technical person)
- "verdict": "Clear" if score >= 8, "Needs Improvement" if score 4-7, "Confusing" if score <= 3
- "reason": one sentence explaining the score
- "suggested_rewrite": a clearer rewrite of the description (only if score <= 7, otherwise null)

Scoring guidance:
- 9-10: A non-technical executive would immediately understand what access is being granted and why it matters.
- 7-8: Mostly clear but contains minor jargon or could be slightly more specific.
- 4-6: Contains technical terms, acronyms, or vague language that would confuse a non-technical approver.
- 1-3: Almost entirely jargon, codes, or abbreviations with no plain-language explanation.

Return ONLY a JSON array of result objects. No markdown, no commentary.\
"""


def build_batch_prompt(batch):
    """Build the user message for a batch of descriptions."""
    items = [{"id": i, "description": desc} for i, desc in batch]
    return (
        "Score the following entitlement descriptions for clarity. "
        "Return a JSON array of results.\n\n"
        + json.dumps(items, indent=2)
    )


def call_api(client, model, batch, max_retries=3):
    """Send a batch to the API and return parsed results. Retries on failure."""
    prompt = build_batch_prompt(batch)
    for attempt in range(1, max_retries + 1):
        try:
            response = client.messages.create(
                model=model,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text.strip()
            # Strip markdown code fences if present
            if text.startswith("```"):
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
                if text.endswith("```"):
                    text = text[:-3].strip()
            results = json.loads(text)
            return results
        except json.JSONDecodeError as e:
            print(f"  Warning: Failed to parse API response (attempt {attempt}/{max_retries}): {e}")
            if attempt < max_retries:
                time.sleep(2 ** attempt)
        except Exception as e:
            print(f"  Warning: API call failed (attempt {attempt}/{max_retries}): {e}")
            if attempt < max_retries:
                time.sleep(2 ** attempt)
    return None


# ---------------------------------------------------------------------------
# Console output
# ---------------------------------------------------------------------------

def verdict_color(verdict):
    """Return ANSI color code for a verdict."""
    colors = {
        "Clear": "\033[92m",       # green
        "Needs Improvement": "\033[93m",  # yellow
        "Confusing": "\033[91m",   # red
    }
    return colors.get(verdict, "")


RESET = "\033[0m"


def print_results_table(scored_rows, desc_col):
    """Print a formatted summary table to the console."""
    # Header
    print()
    print(f"{'#':<5} {'Description':<62} {'Score':<7} {'Verdict':<20}")
    print("-" * 94)

    for i, row in enumerate(scored_rows, 1):
        desc = row[desc_col]
        if len(desc) > 60:
            desc = desc[:57] + "..."
        score = row.get("_score", "?")
        verdict = row.get("_verdict", "?")
        color = verdict_color(verdict)
        print(f"{i:<5} {desc:<62} {score:<7} {color}{verdict:<20}{RESET}")

    # Summary stats
    scores = [row["_score"] for row in scored_rows if isinstance(row.get("_score"), int)]
    if scores:
        avg = sum(scores) / len(scores)
        clear = sum(1 for row in scored_rows if row.get("_verdict") == "Clear")
        needs = sum(1 for row in scored_rows if row.get("_verdict") == "Needs Improvement")
        confusing = sum(1 for row in scored_rows if row.get("_verdict") == "Confusing")
        failed = len(scored_rows) - len(scores)

        print("-" * 94)
        print(f"\nTotal entitlements: {len(scored_rows)}")
        print(f"Average score:      {avg:.1f}/10")
        print(f"\033[92mClear:              {clear}\033[0m")
        print(f"\033[93mNeeds Improvement:  {needs}\033[0m")
        print(f"\033[91mConfusing:          {confusing}\033[0m")
        if failed:
            print(f"Scoring failed:     {failed}")
        print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    args = parse_args()

    # Validate input file
    if not os.path.isfile(args.input_file):
        print(f"Error: Input file not found: {args.input_file}")
        sys.exit(1)

    # Read CSV
    headers, rows = read_input_csv(args.input_file)
    if not rows:
        print("Error: CSV file contains no data rows.")
        sys.exit(1)

    # Determine description column
    desc_col = args.column
    if desc_col and desc_col not in headers:
        print(f"Error: Column '{desc_col}' not found in CSV. Available columns: {', '.join(headers)}")
        sys.exit(1)
    if not desc_col:
        desc_col = detect_description_column(headers)
    if not desc_col:
        print("Could not auto-detect the description column.")
        print(f"Available columns: {', '.join(headers)}")
        print("Please re-run with --column <column_name>")
        sys.exit(1)

    print(f"Using column: '{desc_col}'")
    print(f"Entitlements to score: {len(rows)}")
    print(f"Batch size: {args.batch_size}")
    print(f"Estimated API calls: {(len(rows) + args.batch_size - 1) // args.batch_size}")
    print()

    # Initialise API client
    from anthropic import Anthropic

    client = Anthropic(api_key=args.api_key)

    # Build batches: list of (row_index, description) tuples
    batches = []
    current_batch = []
    for idx, row in enumerate(rows):
        desc = row.get(desc_col, "").strip()
        if not desc:
            # Mark empty descriptions directly
            rows[idx]["_score"] = 1
            rows[idx]["_verdict"] = "Confusing"
            rows[idx]["_reason"] = "Description is empty."
            rows[idx]["_suggested_rewrite"] = "No description provided — please add a clear explanation of what this access grants."
            continue
        current_batch.append((idx, desc))
        if len(current_batch) >= args.batch_size:
            batches.append(current_batch)
            current_batch = []
    if current_batch:
        batches.append(current_batch)

    # Process batches
    for batch_num, batch in enumerate(batches, 1):
        print(f"Processing batch {batch_num}/{len(batches)} ({len(batch)} descriptions)...")
        id_to_row_idx = {i: row_idx for i, (row_idx, _) in enumerate(batch)}
        api_batch = [(i, desc) for i, (_, desc) in enumerate(batch)]

        results = call_api(client, args.model, api_batch)
        if results is None:
            print(f"  Error: Batch {batch_num} failed after retries. Marking as unscored.")
            for _, row_idx in id_to_row_idx.items():
                rows[row_idx]["_score"] = "ERROR"
                rows[row_idx]["_verdict"] = "ERROR"
                rows[row_idx]["_reason"] = "API call failed"
                rows[row_idx]["_suggested_rewrite"] = ""
            continue

        # Map results back to rows
        for result in results:
            api_id = result.get("id")
            if api_id is None or api_id not in id_to_row_idx:
                continue
            row_idx = id_to_row_idx[api_id]
            rows[row_idx]["_score"] = result.get("score", "?")
            rows[row_idx]["_verdict"] = result.get("verdict", "?")
            rows[row_idx]["_reason"] = result.get("reason", "")
            rows[row_idx]["_suggested_rewrite"] = result.get("suggested_rewrite") or ""

        # Mark any items that weren't in the response
        for api_id, row_idx in id_to_row_idx.items():
            if "_score" not in rows[row_idx]:
                rows[row_idx]["_score"] = "?"
                rows[row_idx]["_verdict"] = "?"
                rows[row_idx]["_reason"] = "Not returned by API"
                rows[row_idx]["_suggested_rewrite"] = ""

    # Print console table
    print_results_table(rows, desc_col)

    # Write output CSV
    output_path = args.output_file
    if not output_path:
        base = os.path.splitext(os.path.basename(args.input_file))[0]
        output_path = f"scored_{base}.csv"

    out_headers = headers + ["Score", "Verdict", "Reason", "Suggested Rewrite"]
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=out_headers, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            row["Score"] = row.pop("_score", "")
            row["Verdict"] = row.pop("_verdict", "")
            row["Reason"] = row.pop("_reason", "")
            row["Suggested Rewrite"] = row.pop("_suggested_rewrite", "")
            writer.writerow(row)

    print(f"Results written to: {output_path}")


if __name__ == "__main__":
    main()
