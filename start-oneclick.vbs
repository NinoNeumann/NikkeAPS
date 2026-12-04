Option Explicit
Dim fso, shell, root, worker, runner, command, arg
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)
worker = fso.BuildPath(root, ".venv\Scripts\pythonw.exe")
If Not fso.FileExists(worker) Then
  MsgBox "Python runtime not found. Run setup.cmd first.", 16, "NIKKE collector"
  WScript.Quit 1
End If
runner = fso.BuildPath(root, "launch.pyw")
command = Quote(worker) & " " & Quote(runner)
For Each arg In WScript.Arguments
  command = command & " " & Quote(arg)
Next
shell.CurrentDirectory = root
shell.Run command, 0, False

Function Quote(value)
  Quote = Chr(34) & Replace(value, Chr(34), Chr(34) & Chr(34)) & Chr(34)
End Function
