Attribute VB_Name = "RecordInput"
Option Explicit

' ============================================================
'  半年の記録 入力マクロ
'  ・AddRecord      : 質問に答えるだけで「記録」シートに1件追加
'  ・PlaceButton    : 「記録」シートに［＋記録を追加］ボタンを置く（最初に1回だけ）
' ============================================================

Private Const SHEET_REC As String = "記録"
Private Const SHEET_CAT As String = "カテゴリ一覧"
Private Const FIRST_ROW As Long = 5
Private Const LAST_ROW As Long = 304
Private Const TITLE_BASE As String = "記録を追加"

Public Sub AddRecord()
    Dim ws As Worksheet
    Dim r As Long
    Dim sDate As String
    Dim dRec As Date
    Dim sCat As String
    Dim s1 As String
    Dim s2 As String
    Dim sNum As String
    Dim s3 As String
    Dim sFlag As String
    Dim ans As VbMsgBoxResult
    Dim msg As String

    Set ws = ThisWorkbook.Worksheets(SHEET_REC)
    r = FindEmptyRow(ws)
    If r = 0 Then
        MsgBox "記録欄（" & (LAST_ROW - FIRST_ROW + 1) & "行）が埋まっています。" & vbCrLf & _
               "新しいファイルに切り替えるか、表の行を増やしてください。", vbExclamation, TITLE_BASE
        Exit Sub
    End If

    ' 1. 日付
    Do
        If Not AskText("日付を入力してね（そのままOKで今日）" & vbCrLf & "例：2026/12/10", _
                       TITLE_BASE & "（1/6）", Format(Date, "yyyy/mm/dd"), False, sDate) Then Exit Sub
        If sDate = "" Then sDate = Format(Date, "yyyy/mm/dd")
        If IsDate(sDate) Then Exit Do
        MsgBox "日付の形で入れてね（例：2026/12/10）", vbExclamation, TITLE_BASE
    Loop
    dRec = CDate(sDate)

    ' 2. カテゴリ
    If Not AskCategory(sCat) Then Exit Sub

    ' 3. ①何をした
    If Not AskText("① 何をした？" & vbCrLf & vbCrLf & _
                   "「頑張った」「対応した」ではなく、何を作った・何を変えたかを書く。" & vbCrLf & _
                   "例：空調機の更新時期を一覧表にまとめた", _
                   TITLE_BASE & "（3/6）", "", True, s1) Then Exit Sub

    ' 4. ②何が変わった
    If Not AskText("② 何が変わった？" & vbCrLf & vbCrLf & _
                   "数字が無ければ「誰が楽になったか」「何が防げたか」でOK。" & vbCrLf & _
                   "例：予算協議で更新の根拠をその場で示せるようになった", _
                   TITLE_BASE & "（4/6）", "", True, s2) Then Exit Sub

    ' 5. 数字・根拠（任意）
    If Not AskText("数字・根拠があれば入れてね（無ければ空欄でOK）" & vbCrLf & _
                   "例：月3時間削減、対象42台", _
                   TITLE_BASE & "（5/6）", "", False, sNum) Then Exit Sub

    ' 6. ③次に何をする（任意）
    If Not AskText("③ 次に何をする？（未定なら空欄でOK。あとで追記できる）" & vbCrLf & _
                   "例：来年度の予防保全計画に反映する", _
                   TITLE_BASE & "（6/6）", "", False, s3) Then Exit Sub

    ' 面談で出すか
    ans = MsgBox("この記録を次の面談で出す？", vbYesNoCancel + vbQuestion, TITLE_BASE)
    If ans = vbCancel Then Exit Sub
    If ans = vbYes Then sFlag = "○" Else sFlag = ""

    ' 確認
    msg = "この内容で追加するね。" & vbCrLf & vbCrLf & _
          "日付：" & Format(dRec, "yyyy/mm/dd") & vbCrLf & _
          "カテゴリ：" & sCat & vbCrLf & _
          "① " & s1 & vbCrLf & _
          "② " & s2 & vbCrLf & _
          "数字：" & IIf(sNum = "", "（なし）", sNum) & vbCrLf & _
          "③ " & IIf(s3 = "", "（未定）", s3) & vbCrLf & _
          "面談で出す：" & IIf(sFlag = "", "いいえ", "はい")
    If MsgBox(msg, vbOKCancel + vbInformation, TITLE_BASE) <> vbOK Then Exit Sub

    ' 書き込み（A列No・C列期は数式で自動）
    With ws
        .Cells(r, 2).Value = dRec
        .Cells(r, 4).Value = sCat
        .Cells(r, 5).Value = s1
        .Cells(r, 6).Value = s2
        .Cells(r, 7).Value = sNum
        .Cells(r, 8).Value = s3
        If sFlag = "" Then
            .Cells(r, 9).ClearContents
        Else
            .Cells(r, 9).Value = sFlag
        End If
        .Range(.Cells(r, 1), .Cells(r, 9)).Font.Color = RGB(0, 0, 0)
    End With

    ws.Activate
    ws.Cells(r, 5).Select

    If MsgBox("追加したよ（" & (r - FIRST_ROW + 1) & "行目）。" & vbCrLf & "続けてもう1件入れる？", _
              vbYesNo + vbQuestion, TITLE_BASE) = vbYes Then
        AddRecord
    End If
End Sub

Public Sub PlaceButton()
    Dim ws As Worksheet
    Dim shp As Shape
    Const BTN_NAME As String = "btnAddRecord"

    Set ws = ThisWorkbook.Worksheets(SHEET_REC)

    On Error Resume Next
    ws.Shapes(BTN_NAME).Delete
    On Error GoTo 0

    ' タイトル行の右側（J1あたり）に置く
    Set shp = ws.Shapes.AddShape(msoShapeRoundedRectangle, _
                                 ws.Range("J1").Left + 6, ws.Range("J1").Top + 2, 140, 40)
    With shp
        .Name = BTN_NAME
        .Fill.ForeColor.RGB = RGB(237, 125, 49)
        .Line.Visible = msoFalse
        .TextFrame2.TextRange.Text = "＋ 記録を追加"
        .TextFrame2.TextRange.Font.Size = 13
        .TextFrame2.TextRange.Font.Bold = msoTrue
        .TextFrame2.TextRange.Font.Fill.ForeColor.RGB = RGB(255, 255, 255)
        .TextFrame2.TextRange.ParagraphFormat.Alignment = msoAlignCenter
        .TextFrame2.VerticalAnchor = msoAnchorMiddle
        .Placement = xlFreeFloating
        .OnAction = "AddRecord"
    End With

    MsgBox "「記録」シートにボタンを置いたよ。次からはボタンを押すだけで入力できる。", vbInformation, TITLE_BASE
End Sub

' ---------- 以下、内部で使う部品 ----------

' 次に書き込む空き行を返す（無ければ0）
Private Function FindEmptyRow(ByVal ws As Worksheet) As Long
    Dim r As Long
    For r = FIRST_ROW To LAST_ROW
        If Trim$(CStr(ws.Cells(r, 2).Value)) = "" And Trim$(CStr(ws.Cells(r, 5).Value)) = "" Then
            FindEmptyRow = r
            Exit Function
        End If
    Next r
    FindEmptyRow = 0
End Function

' 文字入力。キャンセルされたら False を返す
Private Function AskText(ByVal prompt As String, ByVal title As String, ByVal defaultText As String, _
                         ByVal required As Boolean, ByRef result As String) As Boolean
    Dim s As String
    Do
        s = InputBox(prompt, title, defaultText)
        If StrPtr(s) = 0 Then
            AskText = False
            Exit Function
        End If
        s = Trim$(s)
        If Not required Or s <> "" Then Exit Do
        MsgBox "ここは必須だよ。短くてもいいので入れてね。", vbExclamation, title
    Loop
    result = s
    AskText = True
End Function

' カテゴリを番号で選ぶ。キャンセルされたら False を返す
Private Function AskCategory(ByRef result As String) As Boolean
    Dim wc As Worksheet
    Dim cats() As String
    Dim n As Long
    Dim r As Long
    Dim i As Long
    Dim listText As String
    Dim s As String

    Set wc = ThisWorkbook.Worksheets(SHEET_CAT)
    ReDim cats(1 To 50)
    n = 0
    For r = 2 To 51
        If Trim$(CStr(wc.Cells(r, 1).Value)) = "" Then Exit For
        n = n + 1
        cats(n) = Trim$(CStr(wc.Cells(r, 1).Value))
    Next r
    If n = 0 Then
        MsgBox "「カテゴリ一覧」シートにカテゴリがありません。", vbExclamation, TITLE_BASE
        AskCategory = False
        Exit Function
    End If

    For i = 1 To n
        listText = listText & i & "：" & cats(i) & vbCrLf
    Next i

    Do
        s = InputBox("カテゴリの番号を入れてね" & vbCrLf & vbCrLf & listText, TITLE_BASE & "（2/6）")
        If StrPtr(s) = 0 Then
            AskCategory = False
            Exit Function
        End If
        s = StrConv(Trim$(s), vbNarrow)
        If IsNumeric(s) And Len(s) <= 3 And InStr(s, ".") = 0 Then
            If CLng(s) >= 1 And CLng(s) <= n Then Exit Do
        End If
        MsgBox "1～" & n & " の番号で入れてね。", vbExclamation, TITLE_BASE
    Loop

    result = cats(CLng(s))
    AskCategory = True
End Function
