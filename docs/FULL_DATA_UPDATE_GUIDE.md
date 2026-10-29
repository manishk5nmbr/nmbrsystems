# Updating projects in bulk with "Download full data"

This guide is for staff who keep the project register up to date. It explains how to download all projects into Excel, edit them, and upload the file back so the same projects are updated.

## Where to find it

**Data Management → Import → Workbook section → "Download full data"**

It sits next to "Download sample Excel".

## The Project Code

Every project now has a permanent **Project Code**, such as `PRJ-000123`.

- The system creates it. You never type or change it.
- It never changes, even if the project's name, block or location changes.
- When you upload the file, each row finds its project by this code.

The code is in **column A** of the downloaded file, shaded grey.

## Step by step

1. Go to **Data Management → Import**.
2. Click **Download full data** and pick one:
   - **Total Excel sheet**: every project you have access to, on one sheet called **All Projects**.
   - **District-wise sheets**: the same projects and values, with one sheet per district (A to Z). Projects with no district are on a **No District** sheet. Sl. No. starts at 1 on each sheet.

   Both files upload back the same way. In the district-wise file, the **District Name** column decides a project's district, not the sheet the row is on.
3. Open it in Excel and change what you need: names, amounts, dates, status, % progress and so on.
4. Save the file as `.xlsx`.
5. On the same Import page, pick the **As-on date** and choose your saved file.
6. Click import and check the summary and the **Issues** tab.
7. Apply the import.

Next time, **download again**. Do not reuse the old file (see the rules below).

## Rules to remember

| Situation | What happens |
|---|---|
| Row has a Project Code | That exact project is updated, even if you renamed it. |
| You left a cell **blank** | The saved value is **kept**. A blank cell never deletes data. |
| You want to **remove** a value | Do it in **Project Master**. Excel cannot clear a value. |
| New project | Add a new row and leave **Project Code empty**. A new project is created and gets its own code. |
| You deleted a row in Excel | Nothing happens to that project. Use Cleanup or Project Master to delete. |
| Same Project Code on two rows (copy-paste) | **Both rows are skipped** and listed under Issues as `DUPLICATE_PROJECT_CODE`. |
| Project Code typed wrong or project deleted | Row is **skipped**, listed as `UNKNOWN_PROJECT_CODE`. Nothing new is created. |
| % and status unchanged | No new progress entry is added for the new as-on date. |
| % or status changed | A progress entry is saved for the as-on date you picked. |

### Grey columns are reference only

These columns are for reading only. Import ignores them, so editing them does nothing:

- Project Code (do not edit), Sl. No.
- Previous Physical / Financial (%)
- Difference in Physical / Financial (%)
- Fund requirement columns

### Percent values

Write percent as a whole number: `45` means 45%, and `1` means 1%.

## Common mistakes

1. **Using an old file.** If someone changed a project in the system after you downloaded, your old file puts the old values back. Always download a fresh copy before editing.
2. **Copy-pasting a row to make a new project.** The copy keeps the same Project Code, so both rows get skipped. Clear the code in the new row.
3. **Changing column headers.** Keep the header row as it is. Renamed headers may not be read.
4. **Typos in District / Block names.** A misspelt block can create a new block entry. Copy names exactly as they appear.
5. **Formulas in cells.** Paste plain values, not formulas, especially if you save from Google Sheets or WPS.

## Quick checklist

- [ ] Downloaded a fresh copy today
- [ ] Did not touch the Project Code column
- [ ] New projects have an empty Project Code
- [ ] Picked the right As-on date
- [ ] Checked the Issues tab before applying
