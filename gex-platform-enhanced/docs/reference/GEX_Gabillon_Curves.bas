Attribute VB_Name = "GEX_Gabillon_Curves"
'==============================================================================================
' GEX_Gabillon_Curves  --  the Gabillon two-factor CEPCI curves, in VBA
'
'   WHAT THIS IS
'   The forward curve and the volatility curve of the Gabillon two-factor model, as
'   worksheet functions plus one macro that builds a sheet and two charts from them.
'   Written for GEX_CEPCI_Calibration_and_Risk_Workbench_v2.0.xlsb, whose Calibration tab
'   holds the REDUCED LBW model (alpha / H1 / H2) and therefore cannot produce either curve:
'   that model's state is a growth RATE with no level to revert towards, so there is no
'   spot-versus-anchor gap to invert, and sheet 05 carries no sigma_S, sigma_L or rho.
'
'   WHAT IT ADDS, AND WHY EACH ONE IS A SEPARATE THING
'   1. A spot/anchor split, with two multipliers you can drive. The forward curve is
'      ln F(tau) = e^(-kappa.tau).lnS + (1 - e^(-kappa.tau)).lnL + drift, so putting the spot
'      ABOVE the anchor tips the curve downward -- a BACKWARDATED curve. The published index
'      is the spot; the anchor is latent and is read out of the history by the filter.
'   2. sigma_F(tau), the volatility of the tau-year forward. On the CEPCI it RISES.
'   3. The reduced LBW model's own term volatility beside it, read from YOUR Calibration tab,
'      as a cross-check: two different structures answering the same question.
'
'   HOW TO USE IT
'   Developer > Visual Basic > File > Import File... > this file. Then either
'     - run GEX_SelfCheck first (it proves the arithmetic against the GEX engine), and
'     - run GEX_BuildGabillonCurves, which adds a sheet "Gabillon curves" with two charts;
'   or call the functions from your own cells. Nothing else in the workbook is touched.
'
'   WHERE THE NUMBERS COME FROM
'   The five parameters below are index_calibration 79012fe5-025c-445c-821c-c09e26e58fce
'   (standing BASIS, terms NOMINAL, window 1963-2025, 63 observations, log L 103.92754029),
'   which is the fit the GEX platform prices TEA runs with. They are INPUTS here: this module
'   evaluates the model at a point, it does not search for the maximum. Change one and the
'   whole sheet moves, which is the point -- but a changed parameter is no longer the
'   calibration of record, and GEX_SelfCheck will say so.
'
'   VERIFICATION
'   Every formula below was transliterated to Python and run against the GEX engine
'   (pf_engine.pricing.gabillon.history) on the 63-point record, 9 Dec 2026:
'       log-likelihood    difference 2.0e-13
'       filtered ln S, ln L   identical to the last digit
'       forward 2026..2030, expected path   worst relative difference 1.8e-15
'       forward p05 and p95   identical
'   It was NOT executed in Excel on the machine that wrote it (no Excel automation there),
'   so run GEX_SelfCheck once: it is a single MsgBox and it checks all four of those.
'
'   TWO THINGS THE CURVES CANNOT TELL YOU, AND MUST NOT BE READ AS TELLING YOU
'   a) sigma_S sits ON ITS LOWER BOUND (0.002). It is declared, not estimated -- annual data
'      carries no information about movement inside a year. So the SHAPE of sigma_F below
'      about two years is the bound's shape, not the data's.
'   b) At kappa 1.92 the forward has forgotten the spot within a year (14.7% of a gap
'      survives 12 months), so a backwardated CEPCI curve is a short-dated object. Even at
'      the kappa floor of 0.05 it slopes down for only three years.
'   The honest fix for both is the MONTHLY CEPCI, which the publisher does publish. Relabelling
'   these annual figures as monthly does not work: the likelihood only ever sees kappa x dt, so
'   the relabel is a change of units that leaves log L identical -- and the record's own header
'   says these are annual AVERAGES, which manufacture autocorrelation rather than reveal it.
'
'   GEX, 9 December 2026. Companion to docs/reference/CEPCI_forward_model.xlsx.
'==============================================================================================
Option Explicit

' ---- the calibration of record (index_calibration 79012fe5-025c-445c-821c-c09e26e58fce) -----
Public Const GEX_KAPPA   As Double = 1.9197648552034037   ' speed of pull, per year.  se 0.713
Public Const GEX_SIGMA_S As Double = 0.002                ' ON ITS BOUND -- declared, not fitted
Public Const GEX_SIGMA_L As Double = 0.06271555902357771  ' anchor volatility.        se 0.0108
Public Const GEX_RHO     As Double = -0.3010960551722207  ' se 108 -- NOT distinguished from 0
Public Const GEX_MU_L    As Double = 0.03566797197172542  ' anchor drift, per year.   se 0.0080

' ---- the filter's own constants. These are the engine's; do not retune them here. -----------
Private Const MEASUREMENT_SD As Double = 0.002   ' the published index is taken as near-exact
Private Const PRIOR_L_SD     As Double = 0.5     ' how little is assumed about the anchor at t0
Private Const PI_            As Double = 3.14159265358979
Private Const Z95            As Double = 1.6448536269514722   ' the GEX band is p05/p95, not P10/P90

' ---- where the history lives in this workbook -----------------------------------------------
Private Const HIST_SHEET As String = "History"    ' col A = year, col B = index level
Private Const HIST_FIRST As Long = 5              ' first level row (1963)
Private Const CALIB_SHEET As String = "Calibration"
Private Const CALIB_PHI  As String = "$B$18"      ' the reduced LBW's phi
Private Const CALIB_Q    As String = "$B$20"      ' the reduced LBW's q
Private Const OUT_SHEET  As String = "Gabillon curves"
Private Const TAU_MAX    As Long = 15


'==============================================================================================
' WORKSHEET FUNCTIONS
'==============================================================================================

Public Function GEX_Decay(ByVal tau As Double, ByVal kappa As Double) As Double
    ' e^(-kappa.tau): the weight the tau-year forward still puts on today's published index.
    GEX_Decay = Exp(-kappa * tau)
End Function


Public Function GEX_SigmaF(ByVal tau As Double, ByVal kappa As Double, _
                           ByVal sigmaS As Double, ByVal sigmaL As Double, _
                           ByVal rho As Double) As Double
    ' The instantaneous volatility of the tau-year FORWARD. A blend of the two factors, by
    ' how much weight the forward still puts on each:
    '     sigma_F(tau)^2 = sigma_S^2.a^2 + 2.rho.sigma_S.sigma_L.a.(1-a) + sigma_L^2.(1-a)^2
    ' At tau = 0 this is sigma_S (today's index); as tau grows it becomes sigma_L (the anchor).
    ' On a traded commodity that is a DECAY (the Samuelson effect). On a published annual cost
    ' index it is a RISE, because the index itself is the quiet thing and the anchor is not.
    Dim a As Double
    a = Exp(-kappa * tau)
    GEX_SigmaF = Sqr(sigmaS * sigmaS * a * a _
                     + 2 * rho * sigmaS * sigmaL * a * (1 - a) _
                     + sigmaL * sigmaL * (1 - a) * (1 - a))
End Function


Public Function GEX_Fwd(ByVal tau As Double, ByVal lnS As Double, ByVal lnL As Double, _
                        ByVal kappa As Double, ByVal sigmaS As Double, ByVal sigmaL As Double, _
                        ByVal rho As Double, ByVal muL As Double, _
                        Optional ByVal P11 As Double = 0, Optional ByVal P12 As Double = 0, _
                        Optional ByVal P22 As Double = 0, Optional ByVal z As Variant) As Double
    ' The forward index level tau years out. Omit z for the EXPECTED level; pass z for a
    ' percentile of the distribution (-1.6448536 = p05, +1.6448536 = p95, the GEX band).
    ' P11/P12/P22 are the filter's own uncertainty about today's state. They are optional only
    ' so the function can be read on its own: pass them, or the band is too narrow by the
    ' amount the filter is unsure, and the result will not match the GEX engine.
    Dim a As Double, I1 As Double, I2 As Double, c1 As Double
    Dim Q11 As Double, m As Double, V As Double
    a = Exp(-kappa * tau)
    I1 = (1 - a) / kappa
    I2 = (1 - a * a) / (2 * kappa)
    c1 = (-sigmaS * sigmaS / 2) * I1 + (muL - sigmaL * sigmaL / 2) * (tau - I1)
    Q11 = sigmaS * sigmaS * I2 _
          + 2 * rho * sigmaS * sigmaL * (I1 - I2) _
          + sigmaL * sigmaL * (tau - 2 * I1 + I2)
    m = a * lnS + (1 - a) * lnL + c1
    V = a * a * P11 + 2 * a * (1 - a) * P12 + (1 - a) * (1 - a) * P22 + Q11
    If V < 0 Then V = 0
    If IsMissing(z) Then
        GEX_Fwd = Exp(m + V / 2)
    Else
        GEX_Fwd = Exp(m + CDbl(z) * Sqr(V))
    End If
End Function


Public Function GEX_GabillonFilter(ByVal years As Range, ByVal levels As Range, _
                                   ByVal kappa As Double, ByVal sigmaS As Double, _
                                   ByVal sigmaL As Double, ByVal rho As Double, _
                                   ByVal muL As Double, ByVal what As String) As Variant
    ' One Kalman pass over the history. `what` picks the output:
    '     "LOGLIK"  the log-likelihood at these parameters (how well they fit the history)
    '     "LNS"     log of the filtered SPOT  -- today's index as the filter reads it
    '     "LNL"     log of the filtered ANCHOR -- the level it is being pulled towards
    '     "P11" / "P12" / "P22"   the filter's remaining uncertainty about that state
    '     "N"       how many observations were used
    ' This is where a backwardated curve comes from: the filter can read a spot BELOW or ABOVE
    ' the anchor, and whichever it reads is what tips the forward curve.
    Dim yv As Variant, lv As Variant
    Dim n As Long, i As Long
    Dim yr() As Double, y() As Double
    Dim R As Double, dt As Double, a As Double, I1 As Double, I2 As Double
    Dim c1 As Double, c2 As Double, Q11 As Double, Q12 As Double, Q22 As Double
    Dim m1 As Double, m2 As Double, P11 As Double, P12 As Double, P22 As Double
    Dim pm1 As Double, pm2 As Double, pP11 As Double, pP12 As Double, pP22 As Double
    Dim v As Double, s As Double, K1 As Double, K2 As Double, ll As Double

    If kappa <= 0 Or sigmaS <= 0 Or sigmaL <= 0 Then
        GEX_GabillonFilter = CVErr(xlErrValue): Exit Function
    End If
    If rho <= -1 Or rho >= 1 Then
        GEX_GabillonFilter = CVErr(xlErrValue): Exit Function
    End If

    If years.Cells.Count <> levels.Cells.Count Then
        GEX_GabillonFilter = CVErr(xlErrRef): Exit Function
    End If
    If years.Cells.Count < 3 Then
        ' Value2 of a single cell is a scalar, not an array, so this must be refused BEFORE
        ' the arrays are read -- not at the n < 3 test further down.
        GEX_GabillonFilter = CVErr(xlErrNum): Exit Function
    End If
    yv = years.Value2: lv = levels.Value2

    ReDim yr(1 To years.Cells.Count): ReDim y(1 To years.Cells.Count)
    n = 0
    For i = 1 To years.Cells.Count
        If IsNumeric(yv(i, 1)) And IsNumeric(lv(i, 1)) Then
            If Len(CStr(yv(i, 1))) > 0 And Len(CStr(lv(i, 1))) > 0 Then
                If CDbl(lv(i, 1)) > 0 Then
                    n = n + 1
                    yr(n) = CDbl(yv(i, 1))
                    y(n) = Log(CDbl(lv(i, 1)))   ' VBA Log is the NATURAL log
                End If
            End If
        End If
    Next i
    If n < 3 Then GEX_GabillonFilter = CVErr(xlErrNum): Exit Function
    If UCase$(what) = "N" Then GEX_GabillonFilter = n: Exit Function

    R = MEASUREMENT_SD * MEASUREMENT_SD
    m1 = y(1): m2 = y(1)                      ' start both states at the first observation
    P11 = R: P12 = 0: P22 = PRIOR_L_SD * PRIOR_L_SD   ' and know almost nothing of the anchor
    ll = 0

    For i = 2 To n
        dt = yr(i) - yr(i - 1)
        If dt <= 0 Then GEX_GabillonFilter = CVErr(xlErrNum): Exit Function
        a = Exp(-kappa * dt)
        I1 = (1 - a) / kappa
        I2 = (1 - a * a) / (2 * kappa)
        c1 = (-sigmaS * sigmaS / 2) * I1 + (muL - sigmaL * sigmaL / 2) * (dt - I1)
        c2 = (muL - sigmaL * sigmaL / 2) * dt
        Q11 = sigmaS * sigmaS * I2 _
              + 2 * rho * sigmaS * sigmaL * (I1 - I2) _
              + sigmaL * sigmaL * (dt - 2 * I1 + I2)
        Q12 = rho * sigmaS * sigmaL * I1 + sigmaL * sigmaL * (dt - I1)
        Q22 = sigmaL * sigmaL * dt

        ' predict
        pm1 = a * m1 + (1 - a) * m2 + c1
        pm2 = m2 + c2
        pP11 = a * a * P11 + 2 * a * (1 - a) * P12 + (1 - a) * (1 - a) * P22 + Q11
        pP12 = a * P12 + (1 - a) * P22 + Q12
        pP22 = P22 + Q22

        ' update on the published level
        v = y(i) - pm1
        s = pP11 + R
        K1 = pP11 / s
        K2 = pP12 / s
        m1 = pm1 + K1 * v
        m2 = pm2 + K2 * v
        P11 = pP11 - K1 * pP11
        P12 = pP12 - K1 * pP12
        P22 = pP22 - K2 * pP12

        ll = ll - 0.5 * (Log(2 * PI_ * s) + v * v / s)
    Next i

    Select Case UCase$(what)
        Case "LOGLIK": GEX_GabillonFilter = ll
        Case "LNS":    GEX_GabillonFilter = m1
        Case "LNL":    GEX_GabillonFilter = m2
        Case "P11":    GEX_GabillonFilter = P11
        Case "P12":    GEX_GabillonFilter = P12
        Case "P22":    GEX_GabillonFilter = P22
        Case Else:     GEX_GabillonFilter = CVErr(xlErrValue)
    End Select
End Function


Public Function GEX_LbwTermVol(ByVal h As Double, ByVal phi As Double, ByVal q As Double) As Double
    ' The REDUCED LBW model's annualised volatility of the log index at horizon h -- the same
    ' quantity your Calibration tab's "Cum variance" column accumulates, read straight off its
    ' fitted phi and q. Here only as a cross-check on the Gabillon figures: two models that
    ' share no code and no state should still agree on how uncertain the index is.
    ' NOTE this is NOT sigma_F: it is the volatility of the INDEX by year h, not of a forward.
    Dim w As Double, cv As Double, i As Long
    If h < 1 Then GEX_LbwTermVol = 0: Exit Function
    w = 0: cv = 0
    For i = 1 To CLng(h)
        w = 1 + phi * w
        cv = cv + q * w * w
    Next i
    GEX_LbwTermVol = Sqr(cv) / Sqr(h)
End Function


Public Function GEX_TermVol(ByVal tau As Double, ByVal kappa As Double, _
                            ByVal sigmaS As Double, ByVal sigmaL As Double, ByVal rho As Double, _
                            ByVal P11 As Double, ByVal P12 As Double, ByVal P22 As Double) As Double
    ' Gabillon's annualised volatility of the log INDEX at horizon tau -- the quantity that is
    ' comparable with GEX_LbwTermVol, and it is NOT sigma_F. The filter's present uncertainty
    ' about today's spot (P11) is taken out, because that is not variance still to arrive.
    Dim a As Double, I1 As Double, I2 As Double, Q11 As Double, V As Double
    a = Exp(-kappa * tau)
    I1 = (1 - a) / kappa
    I2 = (1 - a * a) / (2 * kappa)
    Q11 = sigmaS * sigmaS * I2 _
          + 2 * rho * sigmaS * sigmaL * (I1 - I2) _
          + sigmaL * sigmaL * (tau - 2 * I1 + I2)
    V = a * a * P11 + 2 * a * (1 - a) * P12 + (1 - a) * (1 - a) * P22 + Q11 - P11
    If V < 0 Then V = 0
    GEX_TermVol = Sqr(V) / Sqr(tau)
End Function


'==============================================================================================
' THE MACRO: build the sheet and the two charts
'==============================================================================================

Public Sub GEX_BuildGabillonCurves()
    Dim wb As Workbook, ws As Worksheet, hist As Worksheet
    Dim lastRow As Long, r As Long, tau As Long
    Dim hy As String, hl As String, flt As String
    Dim hasCalib As Boolean, phi As String, qq As String
    Dim firstDataRow As Long, lastDataRow As Long

    Set wb = ActiveWorkbook

    On Error Resume Next
    Set hist = wb.Worksheets(HIST_SHEET)
    On Error GoTo 0
    If hist Is Nothing Then
        MsgBox "No sheet called """ & HIST_SHEET & """ in this workbook." & vbCrLf & vbCrLf & _
               "This macro reads the history from " & HIST_SHEET & " column A (year) and " & _
               "column B (index level), from row " & HIST_FIRST & " down. Change HIST_SHEET " & _
               "or HIST_FIRST at the top of the module if yours differs.", _
               vbExclamation, "Gabillon curves"
        Exit Sub
    End If

    ' How far the history runs is FOUND, not assumed, so a year added next March is picked up.
    lastRow = HIST_FIRST - 1
    For r = HIST_FIRST To HIST_FIRST + 2000
        If IsNumeric(hist.Cells(r, 1).Value) And IsNumeric(hist.Cells(r, 2).Value) Then
            If Len(Trim$(CStr(hist.Cells(r, 1).Value))) > 0 Then lastRow = r
        ElseIf lastRow >= HIST_FIRST Then
            Exit For
        End If
    Next r
    If lastRow < HIST_FIRST + 2 Then
        MsgBox "Found fewer than 3 observations in " & HIST_SHEET & " from row " & _
               HIST_FIRST & ". Nothing to calibrate against.", vbExclamation, "Gabillon curves"
        Exit Sub
    End If

    hy = "'" & HIST_SHEET & "'!$A$" & HIST_FIRST & ":$A$" & lastRow
    hl = "'" & HIST_SHEET & "'!$B$" & HIST_FIRST & ":$B$" & lastRow

    hasCalib = False
    On Error Resume Next
    hasCalib = Not wb.Worksheets(CALIB_SHEET) Is Nothing
    On Error GoTo 0
    phi = "'" & CALIB_SHEET & "'!" & CALIB_PHI
    qq = "'" & CALIB_SHEET & "'!" & CALIB_Q

    Application.DisplayAlerts = False
    On Error Resume Next
    wb.Worksheets(OUT_SHEET).Delete
    On Error GoTo 0
    Application.DisplayAlerts = True
    Set ws = wb.Worksheets.Add(After:=wb.Worksheets(wb.Worksheets.Count))
    ws.Name = OUT_SHEET

    ws.Columns("A").ColumnWidth = 30
    ws.Columns("B:I").ColumnWidth = 15
    ws.Columns("J").ColumnWidth = 74

    ws.Range("A1").Value = "Gabillon two-factor model — forward curve and volatility curve"
    ws.Range("A1").Font.Bold = True
    ws.Range("A1").Font.Size = 14
    ws.Range("A2").Value = "Built by GEX_BuildGabillonCurves from " & HIST_SHEET & " rows " & _
                           HIST_FIRST & "–" & lastRow & ". Every cell below is a live formula."

    ' ---- parameters ---------------------------------------------------------------------
    ws.Range("A4").Value = "PARAMETERS — the calibration of record. Change one and the whole sheet moves."
    ws.Range("A4").Font.Bold = True
    GEX_Par ws, 5, "kappa  (speed of pull, /yr)", GEX_KAPPA, _
        "How fast the index is pulled back to its anchor. se 0.713. Half-life = ln2/kappa = " & _
        Format$(Log(2) / GEX_KAPPA, "0.000") & " yr, so a gap is mostly gone within a year."
    GEX_Par ws, 6, "sigma_S  (index vol)", GEX_SIGMA_S, _
        "ON ITS LOWER BOUND. Declared, not estimated: annual data says nothing about movement " & _
        "inside a year. The shape of sigma_F below ~2 yr is this bound's shape."
    GEX_Par ws, 7, "sigma_L  (anchor vol)", GEX_SIGMA_L, _
        "How much the long-run anchor itself wanders. se 0.0108. This is what sets the band."
    GEX_Par ws, 8, "rho  (correlation)", GEX_RHO, _
        "se 108 — NOT distinguished from zero. Swinging it across its whole range moves " & _
        "sigma_F(1yr) by 0.06 percentage points. Reported, not relied on."
    GEX_Par ws, 9, "mu_L  (anchor drift, /yr)", GEX_MU_L, _
        "The long-run escalation rate. se 0.0080. This is the number that sets the LEVEL of " & _
        "the forward: set it to zero and 2030 falls from 965 to 822."

    ' ---- state --------------------------------------------------------------------------
    flt = "GEX_GabillonFilter(" & hy & "," & hl & ",$B$5,$B$6,$B$7,$B$8,$B$9,"
    ws.Range("A11").Value = "STATE — read out of the history by the Kalman filter"
    ws.Range("A11").Font.Bold = True
    GEX_Fml ws, 12, "ln S  (log spot)", "=" & flt & """LNS"")", _
        "The published index as the filter reads it."
    GEX_Fml ws, 13, "ln L  (log anchor)", "=" & flt & """LNL"")", _
        "The latent level it is being pulled towards. Never published — inferred."
    GEX_Fml ws, 14, "P11", "=" & flt & """P11"")", "The filter's remaining uncertainty, needed for the band."
    GEX_Fml ws, 15, "P12", "=" & flt & """P12"")", ""
    GEX_Fml ws, 16, "P22", "=" & flt & """P22"")", "Uncertainty about the ANCHOR — far larger than about the spot."
    GEX_Fml ws, 17, "log-likelihood", "=" & flt & """LOGLIK"")", _
        "103.92754029 at the calibration of record. A different figure means a changed " & _
        "parameter or a changed history — not a worse model, but no longer the record."
    GEX_Fml ws, 18, "observations used", "=" & flt & """N"")", ""

    ws.Range("A20").Value = "TODAY — is the curve in contango or backwardation?"
    ws.Range("A20").Font.Bold = True
    GEX_Fml ws, 21, "spot", "=EXP(B12)", ""
    GEX_Fml ws, 22, "anchor", "=EXP(B13)", ""
    GEX_Fml ws, 23, "spot / anchor", "=B21/B22", ""
    ws.Range("A24").Value = "reading"
    ws.Range("B24").Formula = "=IF(B23>1.0005,""BACKWARDATION — spot above anchor, so the curve " & _
        "starts high and slopes DOWN"",IF(B23<0.9995,""CONTANGO — spot below anchor, so the " & _
        "curve rises throughout"",""flat — spot sits on the anchor""))"
    ws.Range("B24:C24").Merge
    ws.Range("B24").Font.Bold = True

    ' ---- the two drivers ----------------------------------------------------------------
    ws.Range("A26").Value = "DRIVE THE CURVE — 1.00 is the filter's own state and changes nothing"
    ws.Range("A26").Font.Bold = True
    GEX_Par ws, 27, "spot multiplier", 1#, _
        "Put 1.15 here to push the spot 15% above the anchor: the curve inverts. This is the " & _
        "thing the reduced LBW model cannot do — it has a growth rate and no level."
    GEX_Par ws, 28, "anchor multiplier", 1#, _
        "Lowering this inverts the curve too, but from the FAR end: the spot is unchanged and " & _
        "the destination drops. Two different stories, two different curves."
    GEX_Fml ws, 29, "ln S effective", "=B12+LN(B27)", ""
    GEX_Fml ws, 30, "ln L effective", "=B13+LN(B28)", ""
    GEX_Fml ws, 31, "starting level", "=EXP(B29)", "Where the forward curve begins."
    ws.Range("B5:B9,B27:B28").Interior.Color = RGB(255, 249, 219)

    ' ---- the table ----------------------------------------------------------------------
    ws.Range("A33").Value = "THE CURVES"
    ws.Range("A33").Font.Bold = True
    ws.Range("A34").Value = "tau (yr)"
    ws.Range("B34").Value = "year"
    ws.Range("C34").Value = "e^(-k.tau)"
    ws.Range("D34").Value = "sigma_F(tau)"
    ws.Range("E34").Value = "forward"
    ws.Range("F34").Value = "p05"
    ws.Range("G34").Value = "p95"
    ws.Range("H34").Value = "term vol Gab"
    ws.Range("I34").Value = "term vol LBW"
    ws.Range("A34:I34").Font.Bold = True
    ws.Range("A34:I34").Borders(xlEdgeBottom).LineStyle = xlContinuous

    firstDataRow = 35
    lastDataRow = firstDataRow + TAU_MAX - 1
    For tau = 1 To TAU_MAX
        r = firstDataRow + tau - 1
        ws.Cells(r, 1).Value = tau
        ws.Cells(r, 2).Formula = "='" & HIST_SHEET & "'!$A$" & lastRow & "+A" & r
        ws.Cells(r, 3).Formula = "=GEX_Decay(A" & r & ",$B$5)"
        ws.Cells(r, 4).Formula = "=GEX_SigmaF(A" & r & ",$B$5,$B$6,$B$7,$B$8)"
        ws.Cells(r, 5).Formula = "=GEX_Fwd(A" & r & ",$B$29,$B$30,$B$5,$B$6,$B$7,$B$8,$B$9,$B$14,$B$15,$B$16)"
        ws.Cells(r, 6).Formula = "=GEX_Fwd(A" & r & ",$B$29,$B$30,$B$5,$B$6,$B$7,$B$8,$B$9,$B$14,$B$15,$B$16," & _
                                 Replace(CStr(-Z95), ",", ".") & ")"
        ws.Cells(r, 7).Formula = "=GEX_Fwd(A" & r & ",$B$29,$B$30,$B$5,$B$6,$B$7,$B$8,$B$9,$B$14,$B$15,$B$16," & _
                                 Replace(CStr(Z95), ",", ".") & ")"
        ws.Cells(r, 8).Formula = "=GEX_TermVol(A" & r & ",$B$5,$B$6,$B$7,$B$8,$B$14,$B$15,$B$16)"
        If hasCalib Then
            ws.Cells(r, 9).Formula = "=GEX_LbwTermVol(A" & r & "," & phi & "," & qq & ")"
        Else
            ws.Cells(r, 9).Value = ""
        End If
    Next tau
    ws.Range("C" & firstDataRow & ":C" & lastDataRow).NumberFormat = "0.0000000"
    ws.Range("D" & firstDataRow & ":D" & lastDataRow).NumberFormat = "0.0000%"
    ws.Range("E" & firstDataRow & ":G" & lastDataRow).NumberFormat = "0.00"
    ws.Range("H" & firstDataRow & ":I" & lastDataRow).NumberFormat = "0.0000%"
    ws.Range("A" & firstDataRow & ":I" & lastDataRow).Borders(xlInsideHorizontal).LineStyle = xlNone

    ' ---- what the shapes mean, next to the charts ---------------------------------------
    r = lastDataRow + 2
    GEX_Note ws, r, "READ THE VOLATILITY CURVE'S SHAPE WITH CARE. At kappa " & _
        Format$(GEX_KAPPA, "0.00") & " the curve has reached sigma_L by tau = 3 and is flat " & _
        "from there, so ALL of its shape lies between tau = 0 and tau = 2 — and that is " & _
        "exactly the stretch the annual record cannot speak about. It RISES, which is the " & _
        "mirror of the Samuelson decay of a traded commodity: a published annual cost index " & _
        "is the quiet thing at the front, and its uncertainty is about where the anchor goes."
    r = r + 4
    GEX_Note ws, r, "Column D (sigma_F) and columns H/I (term vol) answer DIFFERENT questions. " & _
        "D is the volatility of a tau-year FORWARD; H and I are the volatility of the INDEX " & _
        "itself by year tau. Reading D's 0.2% front end as the index being riskless next year " & _
        "would be wrong. H and I are the pair to compare: Gabillon against the reduced LBW " & _
        "model read off your own Calibration tab — two structures, one answer."
    r = r + 4
    GEX_Note ws, r, "The forward in columns E–G is the P-measure expectation with a p05/p95 " & _
        "band (z = 1.6449), which is the GEX convention. It is NOT P10/P90 (z = 1.2816): " & _
        "funding.index_exposure prices construction at the top of this band, so a P90 there " & _
        "would understate capital exposure. The band is conditional on these five parameters " & _
        "and is about 10 percentage points narrower on each side than the parameter envelope."

    ' ---- charts -------------------------------------------------------------------------
    GEX_Chart ws, "Volatility curve — sigma_F(tau)", _
              ws.Range("A" & firstDataRow & ":A" & lastDataRow), _
              Array(ws.Range("D" & firstDataRow & ":D" & lastDataRow)), _
              Array("sigma_F(tau)"), 30, 20 + (lastDataRow + 14) * 14, "tau (years to maturity)", True
    GEX_Chart ws, "Forward curve — expected level, p05 and p95", _
              ws.Range("B" & firstDataRow & ":B" & lastDataRow), _
              Array(ws.Range("E" & firstDataRow & ":E" & lastDataRow), _
                    ws.Range("F" & firstDataRow & ":F" & lastDataRow), _
                    ws.Range("G" & firstDataRow & ":G" & lastDataRow)), _
              Array("expected", "p05", "p95"), 480, 20 + (lastDataRow + 14) * 14, "year", False
    GEX_Chart ws, "Cross-check — index term volatility, Gabillon vs reduced LBW", _
              ws.Range("A" & firstDataRow & ":A" & lastDataRow), _
              Array(ws.Range("H" & firstDataRow & ":H" & lastDataRow), _
                    ws.Range("I" & firstDataRow & ":I" & lastDataRow)), _
              Array("Gabillon", "reduced LBW"), 30, 20 + (lastDataRow + 14) * 14 + 290, "horizon (years)", True

    ws.Range("A1").Select
    MsgBox "Sheet """ & OUT_SHEET & """ built from " & HIST_SHEET & " rows " & HIST_FIRST & _
           "–" & lastRow & "." & vbCrLf & vbCrLf & _
           "Three charts: the volatility curve, the forward curve with its p05/p95 band, and " & _
           "the cross-check against the reduced LBW model on your Calibration tab." & vbCrLf & _
           vbCrLf & "To invert the forward curve, put 1.15 in the spot multiplier (B27). To " & _
           "invert it from the far end instead, lower the anchor multiplier (B28)." & vbCrLf & _
           vbCrLf & "Run GEX_SelfCheck to confirm the arithmetic matches the GEX engine.", _
           vbInformation, "Gabillon curves"
End Sub


'==============================================================================================
' SELF-CHECK — run this once. It is how you confirm the module reproduces the GEX engine.
'==============================================================================================

Public Sub GEX_SelfCheck()
    ' Expected values measured against pf_engine.pricing.gabillon.history on the 63-point
    ' record (1963-2025), 9 Dec 2026. If the history in this workbook differs from that record,
    ' the first three checks will fail and that is CORRECT — it is telling you the series moved.
    Const E_SIGMA_F1 As Double = 0.05343128476032581
    Const E_LOGLIK   As Double = 103.92754028761154
    Const E_LNS      As Double = 6.700879654116875
    Const E_LNL      As Double = 6.712201687031248
    Const E_FWD5     As Double = 964.6691252447005

    Dim hist As Worksheet, lastRow As Long, r As Long
    Dim yrs As Range, lvls As Range
    Dim sF As Double, ll As Variant, lnS As Variant, lnL As Variant
    Dim P11 As Variant, P12 As Variant, P22 As Variant, f5 As Double
    Dim msg As String, fails As Long

    sF = GEX_SigmaF(1, GEX_KAPPA, GEX_SIGMA_S, GEX_SIGMA_L, GEX_RHO)
    msg = GEX_Line("sigma_F(1 yr)", sF, E_SIGMA_F1, 0.000000001, fails) & vbCrLf

    On Error Resume Next
    Set hist = ActiveWorkbook.Worksheets(HIST_SHEET)
    On Error GoTo 0
    If hist Is Nothing Then
        MsgBox msg & vbCrLf & "No """ & HIST_SHEET & """ sheet, so the filter checks were " & _
               "not run. The sigma_F check above needs no history.", vbExclamation, "GEX self-check"
        Exit Sub
    End If

    lastRow = HIST_FIRST - 1
    For r = HIST_FIRST To HIST_FIRST + 2000
        If IsNumeric(hist.Cells(r, 1).Value) And IsNumeric(hist.Cells(r, 2).Value) Then
            If Len(Trim$(CStr(hist.Cells(r, 1).Value))) > 0 Then lastRow = r
        ElseIf lastRow >= HIST_FIRST Then
            Exit For
        End If
    Next r
    Set yrs = hist.Range(hist.Cells(HIST_FIRST, 1), hist.Cells(lastRow, 1))
    Set lvls = hist.Range(hist.Cells(HIST_FIRST, 2), hist.Cells(lastRow, 2))

    ll = GEX_GabillonFilter(yrs, lvls, GEX_KAPPA, GEX_SIGMA_S, GEX_SIGMA_L, GEX_RHO, GEX_MU_L, "LOGLIK")
    lnS = GEX_GabillonFilter(yrs, lvls, GEX_KAPPA, GEX_SIGMA_S, GEX_SIGMA_L, GEX_RHO, GEX_MU_L, "LNS")
    lnL = GEX_GabillonFilter(yrs, lvls, GEX_KAPPA, GEX_SIGMA_S, GEX_SIGMA_L, GEX_RHO, GEX_MU_L, "LNL")
    P11 = GEX_GabillonFilter(yrs, lvls, GEX_KAPPA, GEX_SIGMA_S, GEX_SIGMA_L, GEX_RHO, GEX_MU_L, "P11")
    P12 = GEX_GabillonFilter(yrs, lvls, GEX_KAPPA, GEX_SIGMA_S, GEX_SIGMA_L, GEX_RHO, GEX_MU_L, "P12")
    P22 = GEX_GabillonFilter(yrs, lvls, GEX_KAPPA, GEX_SIGMA_S, GEX_SIGMA_L, GEX_RHO, GEX_MU_L, "P22")

    If IsError(ll) Then
        MsgBox msg & vbCrLf & "The filter returned an error on " & HIST_SHEET & " rows " & _
               HIST_FIRST & "-" & lastRow & ".", vbExclamation, "GEX self-check"
        Exit Sub
    End If

    msg = msg & GEX_Line("log-likelihood", CDbl(ll), E_LOGLIK, 0.0000001, fails) & vbCrLf
    msg = msg & GEX_Line("ln S (filtered spot)", CDbl(lnS), E_LNS, 0.0000000001, fails) & vbCrLf
    msg = msg & GEX_Line("ln L (filtered anchor)", CDbl(lnL), E_LNL, 0.0000000001, fails) & vbCrLf

    f5 = GEX_Fwd(5, CDbl(lnS), CDbl(lnL), GEX_KAPPA, GEX_SIGMA_S, GEX_SIGMA_L, GEX_RHO, _
                 GEX_MU_L, CDbl(P11), CDbl(P12), CDbl(P22))
    msg = msg & GEX_Line("forward, 5 years out", f5, E_FWD5, 0.00000001, fails) & vbCrLf

    msg = msg & vbCrLf & "Observations used: " & _
          GEX_GabillonFilter(yrs, lvls, GEX_KAPPA, GEX_SIGMA_S, GEX_SIGMA_L, GEX_RHO, GEX_MU_L, "N") & _
          " (" & HIST_SHEET & " rows " & HIST_FIRST & "-" & lastRow & ")"

    If fails = 0 Then
        MsgBox msg & vbCrLf & vbCrLf & "All checks PASS — this module reproduces the GEX " & _
               "engine's calibration of record.", vbInformation, "GEX self-check"
    Else
        MsgBox msg & vbCrLf & vbCrLf & fails & " check(s) FAILED. If the history in this " & _
               "workbook is not the 63-point 1963-2025 record, that is the reason and the " & _
               "module is still working — compare the observation count. Otherwise the " & _
               "arithmetic has been changed.", vbExclamation, "GEX self-check"
    End If
End Sub


'==============================================================================================
' small helpers
'==============================================================================================

Private Function GEX_Line(ByVal label As String, ByVal got As Double, ByVal want As Double, _
                          ByVal tol As Double, ByRef fails As Long) As String
    Dim d As Double, ok As Boolean
    d = Abs(got - want)
    If Abs(want) > 0.000000000001 Then d = d / Abs(want)
    ok = (d <= tol)
    If Not ok Then fails = fails + 1
    GEX_Line = IIf(ok, "PASS  ", "FAIL  ") & label & "   " & Format$(got, "0.00000000000") & _
               IIf(ok, "", "   expected " & Format$(want, "0.00000000000"))
End Function

Private Sub GEX_Par(ByVal ws As Worksheet, ByVal r As Long, ByVal label As String, _
                    ByVal v As Double, ByVal note As String)
    ws.Cells(r, 1).Value = label
    ws.Cells(r, 2).Value = v
    ws.Cells(r, 2).NumberFormat = "0.00000000000000"
    ws.Cells(r, 10).Value = note
    ws.Cells(r, 10).WrapText = False
End Sub

Private Sub GEX_Fml(ByVal ws As Worksheet, ByVal r As Long, ByVal label As String, _
                    ByVal f As String, ByVal note As String)
    ws.Cells(r, 1).Value = label
    ws.Cells(r, 2).Formula = f
    ws.Cells(r, 2).NumberFormat = "0.00000000000000"
    If Len(note) > 0 Then ws.Cells(r, 10).Value = note
End Sub

Private Sub GEX_Note(ByVal ws As Worksheet, ByVal r As Long, ByVal text As String)
    ws.Cells(r, 1).Value = text
    ws.Range(ws.Cells(r, 1), ws.Cells(r + 2, 9)).Merge
    ws.Cells(r, 1).WrapText = True
    ws.Cells(r, 1).VerticalAlignment = xlTop
End Sub

Private Sub GEX_Chart(ByVal ws As Worksheet, ByVal title As String, ByVal xs As Range, _
                      ByVal ys As Variant, ByVal names As Variant, _
                      ByVal l As Double, ByVal t As Double, ByVal xTitle As String, _
                      ByVal zeroBase As Boolean)
    ' ChartObjects.Add rather than AddChart2: it works on every Excel this workbook may meet,
    ' Mac included. An XY scatter is used so tau is a real numeric axis, not a label.
    Dim co As ChartObject, i As Long
    Set co = ws.ChartObjects.Add(l, t, 430, 270)
    With co.Chart
        .ChartType = xlXYScatterLinesNoMarkers
        Do While .SeriesCollection.Count > 0
            .SeriesCollection(1).Delete
        Loop
        For i = LBound(ys) To UBound(ys)
            With .SeriesCollection.NewSeries
                .Name = names(i)
                .XValues = xs
                .Values = ys(i)
                .Smooth = False
            End With
        Next i
        .HasTitle = True
        .ChartTitle.Text = title
        .ChartTitle.Font.Size = 11
        .HasLegend = (UBound(ys) > LBound(ys))
        If .HasLegend Then .Legend.Position = xlLegendPositionBottom
        With .Axes(xlCategory)
            .HasTitle = True
            .AxisTitle.Text = xTitle
            .AxisTitle.Font.Size = 9
        End With
        ' Zero-based for a volatility, which is a magnitude; NOT for a level, where it would
        ' flatten the very slope the curve is being drawn to show.
        If zeroBase Then .Axes(xlValue).MinimumScale = 0
    End With
End Sub
