import json
import time
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from google import genai
import re # Add this to your imports at the top!

# ==========================================
# 1. SETUP YOUR API KEY HERE
# (Please use a NEW key!)
# ==========================================
API_KEY = ""

client = genai.Client(api_key=API_KEY)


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
        print("\n[!] ERROR: Playwright was still detected by the CAPTCHA.")
        return None

    return raw_text


def extract_data_with_ai(raw_text):
    """Passes the raw text to the AI to extract structured JSON data."""
    print("[3/3] AI is analyzing text and extracting data...")

    prompt = f"""
    You are a highly accurate data extraction API. 
    Read the following text scraped from an IMDb movie page and extract the movie details.

    Return ONLY a valid, raw JSON object. Do not wrap it in markdown blockquotes like ```json.

    Required Keys:
    - "title" (string)
    - "year" (string)
    - "rating" (string: out of 10)
    - "description" (string)
    - "director" (list of strings)
    - "cast" (list of strings)

    Raw Text:
    ---
    {raw_text[:40000]} 
    """

    try:
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt
        )

        result_text = response.text.strip()
        if result_text.startswith("```json"):
            result_text = result_text[7:-3].strip()
        elif result_text.startswith("```"):
            result_text = result_text[3:-3].strip()

        extracted_json = json.loads(result_text)
        return extracted_json

    except json.JSONDecodeError:
        print("\n[!] Error: The AI did not return valid JSON.")
        return None
    except Exception as e:
        print(f"\n[!] AI API Error: {e}")
        return None


def batch_scrape_movies(url_list, override_limits=False):
    """Processes a list of URLs and saves the results to a file."""
    results = []
    print(f"\n=== Starting Batch Job for {len(url_list)} URLs ===")

    for index, url in enumerate(url_list, start=1):
        url = url.strip()
        if not url:
            continue

        print(f"\n--- Processing {index}/{len(url_list)}: {url} ---")
        page_text = fetch_clean_text_with_browser(url)

        if page_text:
            movie_data = extract_data_with_ai(page_text)

            if movie_data:
                # Add the source URL so we know where this data came from
                movie_data['source_url'] = url
                results.append(movie_data)
                print(f"[*] Success: Extracted '{movie_data.get('title', 'Unknown')}'")
            else:
                print(f"[!] Failed to extract AI data for {url}")
        else:
            print(f"[!] Failed to retrieve webpage for {url}")

        # --- RATE LIMITING LOGIC ---
        # Gemini Free Tier limit is 10 Requests Per Minute.
        # We sleep for 7 seconds between calls to safely stay under that limit.
        if index < len(url_list):
            if not override_limits:
                pause_time = 7
                print(f"[~] Rate Limiter: Pausing for {pause_time} seconds to protect your free quota...")
                time.sleep(pause_time)
            else:
                print("[!] Override active: Skipping rate limit pause.")

    # Save everything to a JSON file
    output_filename = "batch_results.json"
    with open(output_filename, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=4, ensure_ascii=False)

    print(f"\n=== Batch Job Complete! ===")
    print(f"Successfully scraped {len(results)} out of {len(url_list)} movies.")
    print(f"All data saved safely to: {output_filename}")
    return results


def main():
    print("=== AI-Powered IMDb Scraper ===")
    print("1. Scrape a single URL")
    print("2. Run a Batch Job (Multiple URLs)")

    choice = input("\nSelect an option (1 or 2): ").strip()

    if choice == '1':
        imdb_url = input("Please paste the IMDb movie URL: ").strip()

        # Clean the URL using Regex in case of messy copy-paste
        match = re.search(r'https?://[^\s)\]]+', imdb_url)
        if not match:
            print("No valid URL found. Exiting.")
            return

        clean_url = match.group(0)

        page_text = fetch_clean_text_with_browser(clean_url)
        if page_text:
            movie_data = extract_data_with_ai(page_text)
            if movie_data:
                print("\n" + "=" * 40)
                print(" FINAL EXTRACTED JSON OUTPUT")
                print("=" * 40)
                print(json.dumps(movie_data, indent=4, ensure_ascii=False))

    elif choice == '2':
        print("\nPaste your IMDb URLs below, separated by commas.")
        urls_input = input("\nURLs: ")

        if not urls_input.strip(): return

        # Split the string, then use Regex to perfectly extract just the links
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

        override_flag = False
        batch_scrape_movies(url_list, override_limits=override_flag)

    else:
        print("Invalid choice. Exiting.")


if __name__ == "__main__":
    main()