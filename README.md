# Pennymac Challenge

This project is my take on Pennymac’s stocks serverless pipeline challenge. I built it as a AWS serverless app that checks a fixed stock watchlist each day, finds the biggest mover, stores the result, and displays the recent history on a frontend.

## Stocks
- AAPL
- MSFT
- GOOGL
- AMZN
- TSLA
- NVDA

## Links

- Frontend: `http://pennymacstocksstack-websitebucket75c24d94-aazp4mhl0ofi.s3-website-us-east-1.amazonaws.com/`
- API: `https://wvhplwbtq3.execute-api.us-east-1.amazonaws.com/prod/movers`

## What it does

The pipeline runs once per day to
1. call the stock API
2. calculate the daily percentage move for each ticker
3. find the stock with the biggest  move
4. store winners in DynamoDB
5. return recent winners through `GET /movers`
6. display the results on a frontend hosted on S3

## Services Used

- AWS CDK
- Lambda
- EventBridge
- DynamoDB
- API Gateway
- S3
- AWS Secrets Manager

## Project Structure

```text
.
├── .github/workflows/
│   ├── ci.yml
│   └── deploy.yml
├── frontend/
│   ├── app.js
│   ├── index.html
│   └── styles.css
├── lambda/
│   ├── api/
│   │   └── app.py
│   └── ingest/
│       └── app.py
├── pennymac_stocks/
│   ├── __init__.py
│   └── stocks_stack.py
├── app.py
├── cdk.json
├── requirements.txt
├── .gitignore
└── README.md
```

## API

### Endpoint

`GET /movers`

### Example

`https://wvhplwbtq3.execute-api.us-east-1.amazonaws.com/prod/movers?limit=7`

### Example response

```json
{
  "items": [
    {
      "date": "2026-03-16",
      "ticker": "AMZN",
      "percent_change": 1.62707,
      "closing_price": 211.74,
      "direction": "UP",
      "error_count": 1
    }
  ],
  "count": 1
}
```

## Deployment

### Prerequisites

- Python 3.10+
- Node.js
- AWS CLI
- AWS CDK CLI

### 1) Create a virtual environment

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2) Configure AWS credentials


```powershell
aws configure --profile pennymac
$env:AWS_PROFILE="pennymac"
$env:AWS_REGION="us-east-1"
aws sts get-caller-identity
```

### 3) Create the stock API secret

```powershell
aws secretsmanager create-secret `
  --name "pennymac/stocks/massive_api_key" `
  --secret-string "YOUR_API_KEY" `
  --profile pennymac `
  --region us-east-1
```

### 4) Bootstrap CDK

```powershell
cdk bootstrap --profile pennymac
```

### 5) Deploy stack

```powershell
cdk deploy --profile pennymac --require-approval never
```

## Error Handling

The pipeline keeps working even if the stock API is unreliable.
The ingest Lambda retries temporary API failures, continues the run if one ticker fails, and records how many ticker requests failed during the run.

## Design

- I used one ingestion Lambda and one retrieval Lambda.
- I used DynamoDB with a fixed partition key and date sort key so it is easily queryable.
- I stored raw API responses in S3 so the selected result is traceable.
- I kept the frontend in HTML/CSS/JS to keep the design minimal and useful.
- The stock API key is stored in AWS Secrets Manager.

## GitHub Actions workflows
- `ci.yml` runs install steps and cdk synth
- `deploy.yml` deploys the stack on push to main

GitHub Actions secrets:
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`
- `MASSIVE_API_KEY`

## Trade-offs

I made the architecture with a scheduled ingestion Lambda, a retrieval Lambda, a DynamoDB table, and an S3-hosted frontend. That made the project easier to review and easier to redeploy. I also added retry logic and partial-failure handling so one ticker does not fail the run. A trade-off I made was using S3 static website hosting for the frontend because it is simple and low-cost. The downside is that the site is served from a plain S3 website endpoint instead of a CloudFront-backed HTTPS setup.