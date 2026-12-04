Option Explicit
Dim fso, shell, root, python, script
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)
python = fso.BuildPath(root, ".venv\Scripts\pythonw.exe")
script = fso.BuildPath(root, "desktop_app.py")
If Not fso.FileExists(python) Then
  MsgBox "Python runtime not found. Run setup.cmd first.", 16, "NikkeAPS"
  WScript.Quit 1
End If
shell.CurrentDirectory = root
shell.Run Chr(34) & python & Chr(34) & " " & Chr(34) & script & Chr(34), 1, False
