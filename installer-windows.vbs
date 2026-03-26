Option Explicit
Dim objFSO, objShell, strDir, strPythonW, strCmd

Set objFSO = CreateObject("Scripting.FileSystemObject")
Set objShell = CreateObject("WScript.Shell")
strDir = objFSO.GetParentFolderName(WScript.ScriptFullName)

Dim pythonLocations(7)
pythonLocations(0) = objShell.ExpandEnvironmentStrings("%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe")
pythonLocations(1) = objShell.ExpandEnvironmentStrings("%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe")
pythonLocations(2) = objShell.ExpandEnvironmentStrings("%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe")
pythonLocations(3) = objShell.ExpandEnvironmentStrings("%LOCALAPPDATA%\Programs\Python\Python310\pythonw.exe")
pythonLocations(4) = "C:\Python312\pythonw.exe"
pythonLocations(5) = "C:\Python311\pythonw.exe"
pythonLocations(6) = "C:\Python310\pythonw.exe"
pythonLocations(7) = "C:\Python39\pythonw.exe"

strPythonW = ""
Dim i
For i = 0 To 7
    If objFSO.FileExists(pythonLocations(i)) Then
        strPythonW = pythonLocations(i)
        Exit For
    End If
Next

If strPythonW = "" Then
    On Error Resume Next
    Dim regPath
    regPath = objShell.RegRead("HKCU\SOFTWARE\Python\PythonCore\3.10\InstallPath\")
    If Err.Number = 0 And regPath <> "" Then
        strPythonW = regPath & "pythonw.exe"
        If Not objFSO.FileExists(strPythonW) Then strPythonW = ""
    End If
    On Error GoTo 0
End If

If strPythonW <> "" Then
    strCmd = """" & strPythonW & """ """ & strDir & "\installer-windows.py"""
Else
    strCmd = "python """ & strDir & "\installer-windows.py"""
End If

objShell.Run strCmd, 0, False
