# Baidu API Key Setup Guide (OpenClaw)

## BAIDU_API_KEY Not Configured

When the `BAIDU_API_KEY` environment variable is not set, follow these steps:

### 1. Get API Key
Visit: **https://console.bce.baidu.com/ai-search/qianfan/ais/console/apiKey**

- Log in to your Baidu Cloud account
- Create an application or view existing API keys
- Copy your **API Key** (only API Key is needed)

### 2. Configure the selected environment

Provide `BAIDU_API_KEY` to the Python process using the selected host's private environment configuration. For the unified CLI, an existing task-approved environment file can be passed with `--env-file`.

### 3. Verify the selected entry

From the actual multi-search Skill directory, inspect the selected backend without making a search request:

```bash
python union_search_cli.py baidu --help
```

When a Baidu API request is authorized, use the unified CLI:

```bash
python union_search_cli.py baidu "test search" --limit 1
```

## Troubleshooting

Check that the selected process receives the configured key and that the target account has Baidu AI Search access and available quota.
