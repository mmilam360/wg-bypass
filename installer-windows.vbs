Set objFSO = CreateObject("Scripting.FileSystemObject")
Set objShell = CreateObject("WScript.Shell")
strDir = objFSO.GetParentFolderName(WScript.ScriptFullName)
strScript = strDir & "\installer-windows.py"

' Try py launcher first (most reliable on modern Windows)
On Error Resume Next
objShell.Run "py """ & strScript & """", 1, False
If Err.Number <> 0 Then
    Err.Clear
    ' Fallback to python
    objShell.Run "python """ & strScript & """", 1, False
End If
On Error GoTo 0
