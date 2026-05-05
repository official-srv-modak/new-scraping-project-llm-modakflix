import json
import time
import re
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
import ollama

# ==========================================
# 1. SETUP YOUR LOCAL MODEL HERE
# You can browse models at: https://ollama.com/library
# Examples: "llama3", "mistral", "phi3"
# ==========================================
OLLAMA_MODEL = "deepseek-r1:8b"


def ensure_model_exists():
    """Checks if the Ollama model exists locally, and downloads it if it doesn't."""
    print(f"\n[System] Checking for local model: '{OLLAMA_MODEL}'...")
    try:
        # ollama.pull will download the model if missing, or do nothing if already up-to-date.
        # This might take a few minutes the very first time if the model is large (e.g., 4GB+)
        ollama.pull(OLLAMA_MODEL)
        print(f"[System] Model '{OLLAMA_MODEL}' is ready!")
    except Exception as e:
        print(f"\n[!] Critical Error: Could not connect to Ollama.")
        print(f"Details: {e}")
        print("-> PLEASE ENSURE THE OLLAMA APP IS INSTALLED AND RUNNING IN THE BACKGROUND.")
        exit(1)


def fetch_clean_text_with_browser(url):
    """Fetches a page using a real headless browser to bypass WAF CAPTCHAs."""
    print(f"\n[1/3] Launching invisible browser to fetch: {url}...")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'
        )

        try:
            page.goto(url, wait_until='domcontentloaded', timeout=60000)
            time.sleep(3)
            html_content = page.content()
        except Exception as e:
            print(f"Error fetching page: {e}")
            browser.close()
            return None

        browser.close()

    print("[2/3] Cleaning HTML into raw text...")
    soup = BeautifulSoup(html_content, 'html.parser')

    for script in soup(["script", "style", "noscript"]):
        script.extract()

    raw_text = soup.get_text(separator=' ', strip=True)

    if "verify that you're not a robot" in raw_text.lower():
        print("\n[!] ERROR: Playwright was detected by the CAPTCHA.")
        return None

    return raw_text


def extract_data_with_local_ai(raw_text):
    """Passes the raw text to local Ollama to extract structured JSON data."""
    print(f"[3/3] Local AI ({OLLAMA_MODEL}) is analyzing text...")

    prompt = f"""
    You are a highly accurate data extraction bot. 
    Read the following text scraped from an IMDb movie page and extract the movie details.

    Required Keys:
    - "title" (string)
    - "year" (string)
    - "rating" (string: out of 10)
    - "description" (string)
    - "director" (list of strings)
    - "cast" (list of strings)

    Raw Text:
    ---
    {raw_text[:20000]} 
    """
    # Note: I reduced the text slice to 20,000 characters to fit safely
    # inside standard local LLM context windows (usually 4k-8k tokens).

    try:
        # We use ollama.chat and enforce JSON formatting
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[{'role': 'user', 'content': prompt}],
            format='json',  # This is Ollama's magic bullet for guaranteed JSON output
            options={
                'temperature': 0.0,  # 0.0 makes it strictly factual, no creative guessing
                'num_ctx': 8192  # Expand context window to handle large webpages
            }
        )

        result_text = response['message']['content'].strip()
        extracted_json = json.loads(result_text)
        return extracted_json

    except json.JSONDecodeError:
        print("\n[!] Error: The local AI did not return valid JSON.")
        return None
    except Exception as e:
        print(f"\n[!] Local AI Error: {e}")
        return None


def batch_scrape_movies(url_list):
    """Processes a list of URLs locally and saves the results."""
    results = []
    print(f"\n=== Starting Local Batch Job for {len(url_list)} URLs ===")

    # We don't need the 7-second sleep limiter anymore because you aren't
    # using a web API! You can go as fast as your computer can handle.

    for index, url in enumerate(url_list, start=1):
        url = url.strip()
        if not url:
            continue

        print(f"\n--- Processing {index}/{len(url_list)}: {url} ---")
        page_text = fetch_clean_text_with_browser(url)

        if page_text:
            movie_data = extract_data_with_local_ai(page_text)

            if movie_data:
                movie_data['source_url'] = url
                results.append(movie_data)
                print(f"[*] Success: Extracted '{movie_data.get('title', 'Unknown')}'")
            else:
                print(f"[!] Failed to extract AI data for {url}")
        else:
            print(f"[!] Failed to retrieve webpage for {url}")

    # Save everything to a JSON file
    output_filename = "local_batch_results.json"
    with open(output_filename, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=4, ensure_ascii=False)

    print(f"\n=== Local Batch Job Complete! ===")
    print(f"Successfully scraped {len(results)} out of {len(url_list)} movies.")
    print(f"All data saved safely to: {output_filename}")
    return results


def main():
    print("=== Local AI-Powered IMDb Scraper (Ollama) ===")

    # Check and pull the model before we do anything else
    ensure_model_exists()

    print("\n1. Scrape a single URL")
    print("2. Run a Batch Job (Multiple URLs)")

    choice = input("\nSelect an option (1 or 2): ").strip()

    if choice == '1':
        imdb_url = input("Please paste the IMDb movie URL: ").strip()

        match = re.search(r'https?://[^\s)\]]+', imdb_url)
        if not match:
            print("No valid URL found. Exiting.")
            return

        clean_url = match.group(0)

        page_text = fetch_clean_text_with_browser(clean_url)
        if page_text:
            movie_data = extract_data_with_local_ai(page_text)
            if movie_data:
                print("\n" + "=" * 40)
                print(" FINAL EXTRACTED JSON OUTPUT")
                print("=" * 40)
                print(json.dumps(movie_data, indent=4, ensure_ascii=False))

    elif choice == '2':
        print("\nPaste your IMDb URLs below, separated by commas.")
        urls_input = input("\nURLs: ")

        if not urls_input.strip(): return

        raw_list = urls_input.split(',')
        url_list = []

        for item in raw_list:
            match = re.search(r'https?://[^\s)\]]+', item)
            if match:
                url_list.append(match.group(0))

        if not url_list:
            print("No valid URLs found in your input.")
            return

        print(f"\n[!] Cleaned and found {len(url_list)} valid URLs to process.")

        # Run the local batch!
        batch_scrape_movies(url_list)

    else:
        print("Invalid choice. Exiting.")


if __name__ == "__main__":
    main()