' AIRA silent tray launcher - double-click to start, no console window.
' Quit: right-click the tray icon -> Quit (also stops backend/frontend).
' NOTE: keep this file ASCII-only; cscript reads it as ANSI by default.
' Use the SYSTEM pythonw.exe, NOT venv\Scripts\pythonw.exe: the venv one is a
' launcher stub that re-executes python.exe (console) and spawns a visible
' conhost/terminal window. The tray script injects the venv site-packages.
Option Explicit
Dim objShell, objFSO, strRoot, strCfg, strHome, strPythonW, strScript, arrLines, i, kv

Set objFSO = CreateObject("Scripting.FileSystemObject")
strRoot = objFSO.GetParentFolderName(WScript.ScriptFullName)
strCfg = objFSO.BuildPath(strRoot, "venv\pyvenv.cfg")
strScript = objFSO.BuildPath(strRoot, "tray_launcher.py")

If Not objFSO.FileExists(strCfg) Then
    MsgBox "venv\pyvenv.cfg not found. Create venv and install requirements first.", 16, "AIRA Error"
    WScript.Quit 1
End If
If Not objFSO.FileExists(strScript) Then
    MsgBox "tray_launcher.py not found.", 16, "AIRA Error"
    WScript.Quit 1
End If

' Read "home = ..." from pyvenv.cfg
strHome = ""
arrLines = Split(objFSO.OpenTextFile(strCfg, 1).ReadAll, vbLf)
For i = 0 To UBound(arrLines)
    If InStr(arrLines(i), "=") > 0 Then
        kv = Split(Trim(arrLines(i)), "=")
        If LCase(Trim(kv(0))) = "home" Then
            strHome = Trim(Replace(kv(1), vbCr, ""))
            Exit For
        End If
    End If
Next
If strHome = "" Then
    MsgBox "Could not read 'home' from venv\pyvenv.cfg.", 16, "AIRA Error"
    WScript.Quit 1
End If
strPythonW = objFSO.BuildPath(strHome, "pythonw.exe")
If Not objFSO.FileExists(strPythonW) Then
    MsgBox "System pythonw.exe not found at: " & strPythonW, 16, "AIRA Error"
    WScript.Quit 1
End If

Set objShell = CreateObject("WScript.Shell")
objShell.CurrentDirectory = strRoot
' WindowStyle 0 = hidden; False = do not wait
objShell.Run """" & strPythonW & """ """ & strScript & """", 0, False
