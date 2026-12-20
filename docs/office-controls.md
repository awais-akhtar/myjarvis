# Voice commands for Office and desktop applications

Jarvis resolves spoken commands into structured actions. The Office tools attach to a running desktop application and operate on its active file. Before editing, activate the intended file in that application. A workbook may use AutoSave, so a change can persist before a separate save request.

## Reproducible commands

| Application | Example | Expected observation |
| --- | --- | --- |
| Excel | List worksheets | Reports the sheet count and up to 30 names |
| Excel | Switch to sheet Quarter One | Activates a visible worksheet by name |
| Excel | Select cells A1 to D5 | Compares the selected address with the requested range |
| Excel | What is the average of B two through B eight? | Reports a result without writing a cell |
| Excel | Put the sum of A1 to A2 in cell B1 | Inserts a formula into an empty, unmerged cell outside the input range |
| Word | How many words in this document? | Reports the word and page counts |
| Word | Find Budget in Word | Selects the first literal match in the main document body |
| Word | Insert a table with four rows and two columns | Appends a blank table and checks its dimensions |
| PowerPoint | Go to slide three | Checks the active editing view against the requested slide ID |
| PowerPoint | Read slide two | Reads up to 2,000 characters from top-level text shapes |
| PowerPoint | Rename slide one to Project One | Updates an existing title placeholder and reads it back |
| PowerPoint | Duplicate slide one | Checks the slide count and position of the copy |
| Office | Set font size to sixteen | Sets the current selection to 16 points |

Excel supports sum, average, numeric count, minimum and maximum. Range endpoints follow the existing Jarvis limit of two column letters and five row digits. To enter a phrase such as “sum of A1 to A2” as plain text, quote it in a typed command. The table limit is 100 rows by 20 columns. Font sizes range from 6 to 96 points.

## Document design and PDF operations

| Example | Expected result |
| --- | --- |
| Design this document in corporate style | Updates Word's Normal, Title, Heading 1 and Heading 2 styles. Direct formatting may override the styles. |
| Turn B2 to C5 into a table | Creates an Excel table with headers and banded rows |
| In Excel, turn the selected data into a pie chart | Creates a chart from two selected columns |
| Make a line chart from B2 to C5 titled Sales | Places a named chart to the right of the source |
| Move slide one to position two | Checks the slide identity at its new position |
| Export the presentation as Review.pdf | Exports a new PDF. Document and workbook select Word and Excel respectively. |
| Make a PDF hello.pdf saying 'Hello there' | Creates a PDF from text locally |
| Combine one.pdf and two.pdf as both.pdf | Appends the pages in the stated order |
| Extract pages 2 through 4 from both.pdf as excerpt.pdf | Copies the inclusive page range |
| Remove page 1 from both.pdf as short.pdf | Creates a copy without page 1 |
| Rotate page 2 of both.pdf as rotated.pdf | Rotates the page 90 degrees clockwise |
| Stamp page 1 of one.pdf with Approved as reviewed.pdf | Adds a footer over the page. A stamp does not redact or erase existing content. |

PDF edits use new workspace filenames. Inputs must be unencrypted and no larger than 25 MB or 500 pages. Text extraction requires a text layer. Page copying does not preserve digital signatures and may omit document-level features such as bookmarks and interactive forms. Inspect the copy before distribution.

## Application-specific shortcuts

The foreground process must match the requested application. File Explorer also requires a folder window. The shortcut receipt documents key delivery. It does not establish that a pane opened or a search succeeded.

| Application | Example commands |
| --- | --- |
| Visual Studio Code | Open command palette in VS Code · Search project in VS Code · Show Explorer in VS Code · Quick open in VS Code · Go to line in VS Code |
| File Explorer | Toggle preview pane in File Explorer · Search in File Explorer |
| Notepad | Find in Notepad · Go to line in Notepad |

## Validation and limits

The local integration checks used temporary, unsaved Office files. The test harness supplied a running application instance directly. Excel returned 15 for the average of 12 and 18, computed 30 from the inserted sum formula, and rejected a second write to the occupied result cell. Word inserted a 3 × 2 table, selected “Budget” and applied a 16-point font. PowerPoint displayed and duplicated the first slide, then a separate test changed a title and retrieved the text.

Additional tests used a header and three observations in B2:C5. Excel created a table and column, bar, line, pie, area and scatter charts. Word reported a 20-point Heading 1 after applying the corporate style. PowerPoint preserved the slide ID after a move. Each application exported a one-page PDF.

Windows UI Automation confirmed the expected controls for all nine shortcuts. The VS Code command palette required dismissing a first-run screen before retrying. Seven synthetic English utterances passed through local Whisper and matched the intended actions. The speech and desktop checks ran separately. These checks exclude microphone transcription, automatic attachment to an existing user session, simultaneous Office instances and protected documents. User-defined keybindings may alter the visible result.

## Interface references

The implementation follows Microsoft's documentation for [Excel ranges](https://learn.microsoft.com/en-us/office/vba/api/excel.worksheet.range), [Word search](https://learn.microsoft.com/en-us/office/vba/api/word.range.find), [table insertion](https://learn.microsoft.com/en-us/office/vba/api/word.tables.add), [slide navigation](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.view.gotoslide), [slide duplication](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.slide.duplicate) and [VS Code keybindings](https://code.visualstudio.com/docs/reference/default-keybindings).
