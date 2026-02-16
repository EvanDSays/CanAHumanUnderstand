# Can A Human Understand? — SailPoint Entitlement Clarity Scorer

A command-line tool that scores SailPoint entitlement descriptions for clarity. It helps Enterprise Security teams identify descriptions that would confuse a non-technical manager or executive reviewing access requests.

## The Problem

Asset owners in SailPoint often write entitlement descriptions full of technical jargon, internal codes, and abbreviations. When an employee requests access, their manager must approve it — but they can't understand what they're approving. This tool scores each description and suggests rewrites for unclear ones.

## Prerequisites

- Python 3.8 or later
- An Anthropic API key ([get one here](https://console.anthropic.com/))

## Installation

```bash
cd CanAHumanUnderstand
pip install -r requirements.txt
```

## Usage

### Basic usage

```bash
python score_entitlements.py --api-key YOUR_API_KEY --input entitlements.csv
```

### Specify output file

```bash
python score_entitlements.py --api-key YOUR_API_KEY --input entitlements.csv --output results.csv
```

### All options

```
python score_entitlements.py --api-key KEY --input FILE [--output FILE] [--batch-size N] [--model MODEL] [--column COL]
```

| Option | Required | Default | Description |
|---|---|---|---|
| `--api-key` | Yes | — | Your Anthropic API key |
| `--input` | Yes | — | Path to the input CSV file |
| `--output` | No | `scored_<input>.csv` | Path to the output CSV file |
| `--batch-size` | No | `20` | Descriptions per API call (higher = fewer calls, lower cost) |
| `--model` | No | `claude-sonnet-4-5-20250929` | Anthropic model to use |
| `--column` | No | Auto-detect | Name of the CSV column containing descriptions |

## Input CSV Format

The tool expects a CSV file with headers. It will auto-detect the description column by looking for common names like `Description`, `Entitlement Description`, `Detail`, etc. If auto-detection fails, use the `--column` flag.

All original columns are preserved in the output.

### Example input

```csv
Entitlement Name,Description,Application
Financial Report Viewer,"Grants read-only access to view quarterly and annual financial reports.",Finance Portal
SAP_GRP_FI_AP_01,"SAP FI-AP posting authorization level 01 for company code 1000.",SAP ERP
```

## Output

### Console

The tool prints a color-coded table with scores and a summary:

```
#     Description                                                    Score   Verdict
----------------------------------------------------------------------------------------------
1     Grants read-only access to view quarterly and annual fina...   9       Clear
2     SAP FI-AP posting authorization level 01 for company code...   2       Confusing
----------------------------------------------------------------------------------------------

Total entitlements: 2
Average score:      5.5/10
Clear:              1
Needs Improvement:  0
Confusing:          1
```

### Output CSV

The output CSV contains all original columns plus four new columns:

| Column | Description |
|---|---|
| `Score` | 1–10 clarity rating |
| `Verdict` | `Clear` (8–10), `Needs Improvement` (4–7), or `Confusing` (1–3) |
| `Reason` | One-sentence explanation of the score |
| `Suggested Rewrite` | A clearer version (only for scores 7 and below) |

## Scoring Scale

| Score | Verdict | Meaning |
|---|---|---|
| 9–10 | Clear | A non-technical executive would immediately understand the access being granted |
| 7–8 | Clear | Mostly understandable with minor jargon |
| 4–6 | Needs Improvement | Contains technical terms or vague language that would confuse a non-technical approver |
| 1–3 | Confusing | Almost entirely jargon, codes, or abbreviations with no plain-language explanation |

## Cost Optimization

The tool batches multiple descriptions into a single API call (default: 20 per call). A CSV with 200 entitlements will use roughly 10 API calls instead of 200, significantly reducing cost and latency.

## Try It Out

A sample CSV is included:

```bash
python score_entitlements.py --api-key YOUR_API_KEY --input sample_entitlements.csv
```
