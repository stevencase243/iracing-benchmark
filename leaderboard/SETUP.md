# Leaderboard setup (about 5 minutes, once)

1. Open https://sheets.new and name the sheet **iRacing Benchmark Leaderboard**.
2. Click **Extensions > Apps Script**.
3. In the editor, select everything in `Code.gs` and replace it with the contents of `Code.gs` from this folder.
4. Click the **+** next to Files, choose **HTML**, name it `Index` (no extension) and paste in the contents of `Index.html`.
5. Click **Save** (the disk icon).
6. Click **Deploy > New deployment**. Next to "Select type", click the gear and choose **Web app**.
   - Execute as: **Me**
   - Who has access: **Anyone**
7. Click **Deploy**, then **Authorize access** and allow it with your Google account.
   Google warns that the app isn't verified, because you wrote it yourself: click **Advanced**, then **Go to (project name)**.
8. Copy the **Web app URL** (it ends in `/exec`) and send it to Claude. That URL is both the public leaderboard page and the address the program submits to.

## Looking after it
- Every result is a row in the **Results** tab of the sheet.
- To hide a result, type `hide` in its **Hidden** column. To remove it for good, delete the row.
- After changing the code, use **Deploy > Manage deployments > edit (pencil) > Version: New version** so the URL stays the same.
