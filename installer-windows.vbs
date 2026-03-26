Set objFSO = CreateObject("Scripting.FileSystemObject")
Set objShell = CreateObject("WScript.Shell")
strDir = objFSO.GetParentFolderName(WScript.ScriptFullName)
strScript = strDir & "\installer-windows.py"
' Use cmd /c start with pythonw to guarantee no console window
strCmd = "cmd /c start """" /b pythonw """ & strScript & """"
objShell.Run strCmd, 0, True
