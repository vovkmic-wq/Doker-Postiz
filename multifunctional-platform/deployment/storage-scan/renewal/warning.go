package renewal

import "time"

// RenewalProgress must come from the trusted cycle controller. Verified
// means the isolated restore of this successor passed. Imported is set
// only after OMV has checked the complete archive. No flag grants admission.
type RenewalProgress struct {
	Verified        bool
	Imported        bool
	Total, Received int64
}

type RenewalWarning struct {
	Code     string     `json:"code"`
	Stage    string     `json:"stage"`
	Urgent   bool       `json:"urgent"`
	Received int64      `json:"received_bytes"`
	Total    int64      `json:"total_bytes"`
	Forecast *time.Time `json:"forecast"`
	Deadline time.Time  `json:"deadline"`
	Action   string     `json:"operator_action"`
}

// Warning is diagnostic only. Never feed an alert back into admission.
// Unknown progress uses the projected archive size until measured.
func (w Window) Warning(now time.Time, p RenewalProgress) RenewalWarning {
	a := RenewalWarning{Code: "INVALID_PROGRESS", Stage: "capture", Received: p.Received, Total: p.Total, Deadline: w.Deadline.UTC(), Action: "Сверьте состояние копии и счётчики передачи."}
	if p.Verified {
		a.Stage = "transfer"
	}
	if p.Imported {
		a.Stage = "signer"
	}
	if now.IsZero() || w.Start.IsZero() || !w.Start.Before(w.SwitchBy) || !w.SwitchBy.Before(w.Deadline) || w.Budget <= w.Retry || w.Retry <= 0 || w.Rate <= 0 || w.Projected <= 0 {
		a.Code = "INVALID_WINDOW"
		a.Urgent = true
		a.Action = "Проверьте сроки и параметры подтверждённого поколения."
		return a
	}
	status := w.Status(now, p.Verified)
	if status == "EXPIRED" {
		a.Code = status
		a.Urgent = true
		a.Action = "Проверьте действующие доказательства и восстановите допуск по свежей копии."
		return a
	}
	a.Urgent = status == "RETRY_RESERVE_USED"
	if p.Total < 0 || p.Received < 0 || p.Received > p.Total || (!p.Verified && (p.Received != 0 || p.Imported)) || p.Imported && (p.Total == 0 || p.Total != p.Received) {
		return a
	}
	if a.Total == 0 {
		a.Total = w.Projected
	}
	const maxSec = int64((1<<63 - 1) / time.Second)
	// The original budget contains a full retry. Forecast the first
	// attempt separately so a normal start never produces a false alarm.
	duration := w.Budget - w.Retry
	from := now.UTC()
	if from.Before(w.Start) {
		from = w.Start.UTC()
	}
	if p.Verified {
		transfer := ceil(a.Total-p.Received, w.Rate)
		if transfer > maxSec-900 {
			return a
		}
		duration = 300 + transfer + 300 + 300 // importer poll, verification and handoff
		if p.Imported {
			duration = 300
		}
	}
	if duration > maxSec {
		return a
	}
	forecast := from.Add(time.Duration(duration) * time.Second)
	a.Forecast = &forecast
	a.Code = status
	if status == "SIGNER_LATE" && !p.Imported {
		a.Code = "TRANSFER_LATE"
	}
	if status == "OK" && p.Verified && forecast.After(w.SwitchBy) {
		a.Code = "RETRY_RESERVE_AT_RISK"
	}
	if a.Code == "OK" {
		a.Action = ""
		return a
	}
	switch a.Stage {
	case "capture":
		a.Action = "Проверьте захват VM113 и изолированное восстановление."
	case "transfer":
		a.Action = "Проверьте приём архива на OMV и продвижение передачи."
	case "signer":
		a.Action = "Проверьте выдачу подписи OMV и переключение поколения на VM113."
	}
	return a
}
