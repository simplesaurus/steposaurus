# Run a pipeline you were sent

1. **Save the `.md` file** somewhere in your home folder: Downloads,
   Documents or the Desktop are found fastest. Steposaurus looks for the
   file by itself, so don't rename it to something else in a hidden folder.
2. **Copy the line for your computer** from the top of the file. It starts
   `powershell` on Windows, and `(curl` on a Mac or Linux. Copy the
   whole line.
3. **Paste it and press Enter.**

    === "Windows"

        Open the Start menu, type `PowerShell` and open it. Right-click
        to paste.

    === "Mac"

        Open **Terminal** (Applications → Utilities) and press ++cmd+v++.

    === "Linux"

        Open a terminal and press ++ctrl+shift+v++.

4. **Allow it.** The first time, the page shows what the pipeline does and
   what software it needs. Read it, then click **Allow and continue**.
   See [Safety](../explanation/safety.md) for what allowing means.
5. **Choose the inputs** on the Setup tab, and click **Run**.

Keep the terminal window open until you've finished: closing it closes the
page. The window shows each step and item as it's done.

## The next time

Paste the same line. It's faster: nothing needs installing, and the page
remembers the inputs and output folder you used last.

## If it doesn't start

| What you see | What to do |
|---|---|
| *Couldn't find the pipeline file on this computer* | Save the `.md` file into Downloads or Documents, and paste the line again. |
| The terminal shows `∙` or `>` and waits | The line was cut short when you copied it. Copy the whole line again. |
| *running scripts is disabled* (Windows) | Copy the line from the file again: it includes `-ExecutionPolicy Bypass`, which allows it for this line only. |
| The page shows **Problems** | The pipeline file has a mistake. Send the messages to whoever wrote it. |

More in [Fix a problem](problems.md).
