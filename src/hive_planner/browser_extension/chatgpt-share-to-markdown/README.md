# ChatGPT Share to Markdown

Chrome extension that exports a ChatGPT **shared link** (`https://chatgpt.com/share/...`) or an open conversation (`/c/...`) to a local `.md` file.

**Full conversation text:** Export uses ChatGPT’s own backend APIs (`/backend-api/share/{id}` or `/backend-api/conversation/{id}`), not only what is rendered in the browser. Long threads are often truncated in the UI; the API returns the complete message tree.

## Install (unpacked)

1. Open `chrome://extensions`
2. Enable **Developer mode**
3. Click **Load unpacked**
4. Select this folder: `chatgpt-share-to-markdown`

## Use

1. Open your share URL, for example:
   `https://chatgpt.com/share/REMOVED`
2. Wait for the chat to finish loading
3. Click the green **Export MD** tab on the right edge of the page, **or** click the extension icon → **Export conversation**

On success, the file includes every user/assistant message from the API. If the API call fails, the extension falls back to visible DOM text (with a warning) and may scroll to load more turns.

For private `/c/...` chats you must be **logged in** to ChatGPT in the same browser so the extension can use your session token.

## Privacy

Everything runs locally in your browser. No data is sent to any server.

## Notes

- If ChatGPT changes its page structure, selectors in `content/content.js` may need updating.
- File attachments are exported as their visible labels (e.g. uploaded PDF names), not the file bytes.
