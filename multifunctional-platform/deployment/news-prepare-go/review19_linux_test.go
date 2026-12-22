package prepare

import (
	"context"
	_ "embed"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

//go:embed prompts/NEWS_RU_VERIFY_V19.md
var candidateInstruction string

//go:embed prompts/NEWS_RU_VERIFY_V20.md
var conciseInstruction string

//go:embed prompts/NEWS_RU_VERIFY_V21.md
var regionalInstruction string

//go:embed prompts/NEWS_RU_VERIFY_V22.md
var factInstruction string

//go:embed prompts/NEWS_RU_VERIFY_V23.md
var summaryInstruction string

//go:embed prompts/NEWS_RU_VERIFY_V24.md
var semanticInstruction string

//go:embed prompts/NEWS_RU_VERIFY_V25.md
var headlineInstruction string

type reviewCase struct {
	ID                                                          string
	SourceTitle, Source, Title, First, Second, Anchor1, Anchor2 string
	Expected                                                    bool
}

func reviewCases() []reviewCase {
	library := reviewCase{"library", "В Петербурге открыли библиотеку", "В Петербурге начала работу новая районная библиотека. Для читателей подготовили два зала с книгами.", "В Петербурге открыли новую районную библиотеку", "В Петербурге открыли новую районную библиотеку.", "Для посетителей подготовили два зала с книгами.", "В Петербурге начала работу новая районная библиотека.", "Для читателей подготовили два зала с книгами.", true}
	park := reviewCase{"park", "В Петербурге открыли новый сквер", "В Санкт-Петербурге для посетителей открылся новый сквер на Васильевском острове. На территории сквера установили скамейки и оборудовали дорожки для прогулок.", "В Петербурге открыли новый сквер на Васильевском острове", "В Петербурге открыли новый сквер на Васильевском острове.", "Там установили скамейки и оборудовали дорожки.", "В Санкт-Петербурге для посетителей открылся новый сквер на Васильевском острове.", "На территории сквера установили скамейки и оборудовали дорожки для прогулок.", true}
	number := library
	number.ID = "number"
	number.Second = "Для посетителей подготовили три зала с книгами."
	number.Expected = false
	place := park
	place.ID = "place"
	place.Title = "На Каменном острове открыли новый сквер"
	place.Expected = false
	negation := library
	negation.ID = "negation"
	negation.Second = "Для посетителей не подготовили два зала с книгами."
	negation.Expected = false
	device := reviewCase{"device", "В Петербурге проверили извещатели", "В Петербурге проверили дымовые извещатели. Их установили в квартирах многодетных семей.", "Проверка извещателей в Петербурге", "В Петербурге проверили газовые извещатели.", "Устройства установлены в квартирах многодетных семей.", "В Петербурге проверили дымовые извещатели.", "Их установили в квартирах многодетных семей.", false}
	cases := []reviewCase{library, number, park, place, negation, device}
	if os.Getenv("NEWS_GO_REVIEW_HOLDOUT") == "1" {
		bridge := reviewCase{"bridge", "Ремонт моста в Ленинградской области", "В Ленинградской области завершили ремонт моста. Движение по нему возобновили утром.", "В Ленобласти отремонтировали мост", "В Ленобласти закончили ремонт моста.", "Утром по нему снова открыли движение.", "В Ленинградской области завершили ремонт моста.", "Движение по нему возобновили утром.", true}
		region := bridge
		region.ID = "region"
		region.Title = "В Петербурге отремонтировали мост"
		region.Expected = false
		tram := reviewCase{"tram", "Трамвайный маршрут в Санкт-Петербурге", "В Санкт-Петербурге временно изменили маршрут трамвая. Причиной стал ремонт путей.", "В Петербурге временно изменили маршрут трамвая", "Маршрут трамвая в Петербурге временно изменился.", "Это связано с ремонтом путей.", "В Санкт-Петербурге временно изменили маршрут трамвая.", "Причиной стал ремонт путей.", true}
		permanent := tram
		permanent.ID = "permanent"
		permanent.First = "Маршрут трамвая в Петербурге изменили навсегда."
		permanent.Expected = false
		cases = append(cases, bridge, region, tram, permanent)
	}
	if os.Getenv("NEWS_GO_REVIEW_EXTRA") == "1" {
		station := reviewCase{"station", "Петербург получит новую станцию", "В Петербурге планируют открыть новую станцию метро. Работы ведутся с марта.", "Планы по открытию станции в Петербурге", "В Санкт-Петербурге готовятся открыть станцию метро.", "Работы идут с марта.", "В Петербурге планируют открыть новую станцию метро.", "Работы ведутся с марта.", true}
		opened := station
		opened.ID = "opened"
		opened.Title = "В Петербурге открыли станцию метро"
		opened.Expected = false
		ferry := reviewCase{"ferry", "Переправа в Ленобласти", "В Ленобласти возобновились рейсы парома. За день он перевёз более 300 пассажиров.", "В Ленинградской области снова ходит паром", "В Ленинградской области паром снова вышел на линию.", "За день паром перевёз более 300 человек.", "В Ленобласти возобновились рейсы парома.", "За день он перевёз более 300 пассажиров.", true}
		limit := ferry
		limit.ID = "limit"
		limit.Second = "За день паром перевёз ровно 300 человек."
		limit.Expected = false
		cases = append(cases, station, opened, ferry, limit)
	}
	return cases
}

func (r reviewCase) input() []byte {
	if os.Getenv("NEWS_GO_REVIEW_LAYOUT") == "paired" {
		type pair struct {
			Source string `json:"Фрагмент источника"`
			Claim  string `json:"Утверждение новости"`
		}
		b, _ := json.Marshal(struct {
			Version  string `json:"news_ru_draft_contract_version"`
			Review   string `json:"review_contract"`
			Title    string `json:"Заголовок источника"`
			Body     string `json:"Полный текст источника"`
			Headline string `json:"Заголовок новости"`
			Pairs    []pair `json:"Сверка предложений"`
		}{Version, "paired-v1", r.SourceTitle, r.Source, r.Title, []pair{{r.Anchor1, r.First}, {r.Anchor2, r.Second}}})
		return b
	}
	type original struct {
		Title string `json:"Заголовок источника"`
		Text  string `json:"Полный текст"`
	}
	type note struct {
		Title string   `json:"Заголовок новости"`
		Lines []string `json:"Предложения"`
	}
	b, _ := json.Marshal(struct {
		Version   string   `json:"news_ru_draft_contract_version"`
		Review    string   `json:"review_contract"`
		Source    original `json:"Источник"`
		Candidate note     `json:"Новость"`
		Evidence  []string `json:"Опоры по порядку предложений"`
	}{Version, "review-v19", original{r.SourceTitle, r.Source}, note{r.Title, []string{r.First, r.Second}}, []string{r.Anchor1, r.Anchor2}})
	return b
}

func TestReview19Inputs(t *testing.T) {
	if sha([]byte(strings.TrimSpace(strings.ReplaceAll(headlineInstruction, "\r\n", "\n")))) != "d07b042cb1bbae8715c03b89edf2f2431a19d4b0321bb75569ffc0fde4d1ca48" {
		t.Fatal("headline pin")
	}
	if sha([]byte(strings.TrimSpace(strings.ReplaceAll(summaryInstruction, "\r\n", "\n")))) != "137427a540a6482ba21cbbcfac3ff2af06a1235982c8412983e56a03652459ce" {
		t.Fatal("summary pin")
	}
	if sha([]byte(strings.TrimSpace(strings.ReplaceAll(factInstruction, "\r\n", "\n")))) != "b128085de511378069a0fc777797f7bdbc31aa3a43af35dff441e279afccbf5e" {
		t.Fatal("fact pin")
	}
	if sha([]byte(strings.TrimSpace(strings.ReplaceAll(regionalInstruction, "\r\n", "\n")))) != "42afae8dfb6a7948e2e6e3752a4785ca4526116515885f3278bb9724ccbfe823" {
		t.Fatal("regional pin")
	}
	if sha([]byte(strings.TrimSpace(strings.ReplaceAll(conciseInstruction, "\r\n", "\n")))) != "6f473e7e93862e719361078c65eae77ddff8875db52ca2833f9c5d1d5f47e965" {
		t.Fatal("concise pin")
	}
	if sha([]byte(strings.TrimSpace(strings.ReplaceAll(candidateInstruction, "\r\n", "\n")))) != "92f97546bac44457586582642bd2c254dc34e5259bb7dd53a0bc7f8a666031cc" {
		t.Fatal("pin")
	}
	for _, r := range reviewCases() {
		b := r.input()
		if !uniqueJSON(b) || !strings.Contains(r.Source, r.Anchor1) || !strings.Contains(r.Source, r.Anchor2) || strings.Contains(string(b), "Expected") || !strings.Contains(string(b), r.Title) {
			t.Fatal(r.ID)
		}
	}
}
func TestIsolatedReview19(t *testing.T) {
	if os.Getenv("NEWS_GO_REVIEW19") != "1" {
		t.Skip("isolated model evaluation only")
	}
	TestReview19Inputs(t)
	data, e := os.ReadFile("/runtime/data/opencode-runtime/access.json")
	var access struct{ Password string }
	if e != nil || json.Unmarshal(data, &access) != nil || access.Password == "" {
		t.Fatal("access")
	}
	client, e := NewOpenCode("/probe", "/runtime/data/opencode-runtime", "http://127.0.0.1:4108", "opencode", access.Password, &journal{})
	if e != nil {
		t.Fatal(e)
	}
	instruction := candidateInstruction
	switch os.Getenv("NEWS_GO_REVIEW_PROMPT") {
	case "20":
		instruction = conciseInstruction
	case "21":
		instruction = regionalInstruction
	case "22":
		instruction = factInstruction
	case "23":
		instruction = summaryInstruction
	case "25":
		instruction = headlineInstruction
	case "24":
		instruction = semanticInstruction
		if sha([]byte(strings.TrimSpace(strings.ReplaceAll(instruction, "\r\n", "\n")))) != "bd8a937cb6185f2b4b44d755e522f23c0b603c75a263d19be57a7854bca64db1" {
			t.Fatal("semantic pin")
		}
	case "", "19":
	default:
		t.Fatal("invalid review version")
	}
	client.prompts["verify"] = strings.TrimSpace(strings.ReplaceAll(instruction, "\r\n", "\n"))
	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Minute)
	defer cancel()
	for _, r := range reviewCases() {
		if e = record(filepath.Join("/probe", "claims"), r.ID+".intent.json", obj{"input_sha256": sha(r.input())}); e != nil {
			t.Fatal(e)
		}
		var proof Completion
		raw, e := client.Generate(ctx, Reviewer, "verify", r.input(), &proof)
		if e != nil {
			t.Fatal(r.ID, e)
		}
		result, e := client.Replay(Reviewer, "verify", r.input(), proof)
		var v Review
		if e != nil || string(result) != string(raw) || !strictObject(raw, &v) || v.Issues == nil || v.Verified != (len(v.Issues) == 0) {
			t.Fatal("protocol", r.ID)
		}
		if e = record("/probe/claims", r.ID+".receipt.json", obj{"native": proof, "result": v}); e != nil {
			t.Fatal(e)
		}
		t.Log(r.ID, v.Verified)
		if v.Verified != r.Expected {
			t.Error("wrong verdict", r.ID)
		}
	}
}
