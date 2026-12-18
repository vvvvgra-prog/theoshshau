package main

import (
	"encoding/json"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/gorilla/mux"
	"gorm.io/gorm"
)

type OCRProcessor struct {
	DB *gorm.DB
}

func NewOCRProcessor(db *gorm.DB) *OCRProcessor {
	return &OCRProcessor{DB: db}
}

func SetupOCRRoutes(r *mux.Router, ocr *OCRProcessor) {
	r.HandleFunc("/api/ocr/process", ocr.processImage).Methods("POST")
	r.HandleFunc("/api/ocr/scan-cards", ocr.scanCardsFromGallery).Methods("POST")
	r.HandleFunc("/api/ocr/detect-card/{photoId}", ocr.detectCardInPhoto).Methods("GET")
}

func (ocr *OCRProcessor) processImage(w http.ResponseWriter, r *http.Request) {
	var body struct {
		PhotoID  uint   `json:"photo_id"`
		TargetID uint   `json:"target_id"`
		TextData string `json:"text_data"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		jsonError(w, "invalid body", 400)
		return
	}
	if body.TargetID == 0 {
		jsonError(w, "target_id required", 400)
		return
	}

	// متن از کجا بیاد؟
	textData := body.TextData
	if textData == "" && body.PhotoID > 0 {
		var photo GalleryPhoto
		if err := ocr.DB.First(&photo, body.PhotoID).Error; err == nil {
			if photo.OCRText != "" {
				textData = photo.OCRText
			}
		}
	}

	cardNumbers := extractCardNumbers(textData)
	newCards := 0
	updated := 0

	for _, num := range cardNumbers {
		var existing BankCard
		err := ocr.DB.Where("target_id = ? AND card_number = ?", body.TargetID, num).
			First(&existing).Error
		if err == nil {
			ocr.DB.Model(&existing).Update("confidence", 0.85)
			updated++
			continue
		}
		card := BankCard{
			TargetID:   body.TargetID,
			CardNumber: num,
			BankName:   detectBank(num),
			Source:     "ocr",
			Confidence: 0.85,
			CreatedAt:  time.Now(),
		}
		ocr.DB.Create(&card)
		newCards++
	}

	jsonRespond(w, 200, map[string]interface{}{
		"ok":            true,
		"cards_found":   len(cardNumbers),
		"cards_new":     newCards,
		"cards_updated": updated,
		"card_numbers":  cardNumbers,
	})
}

func (ocr *OCRProcessor) scanCardsFromGallery(w http.ResponseWriter, r *http.Request) {
	var body struct {
		TargetID uint `json:"target_id"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		jsonError(w, "invalid body", 400)
		return
	}
	if body.TargetID == 0 {
		jsonError(w, "target_id required", 400)
		return
	}

	// عکس‌های کارت‌دار که OCR نشدن رو پیدا کن
	var photos []GalleryPhoto
	ocr.DB.Where("target_id = ? AND has_card_data = ? AND ocr_done = ?",
		body.TargetID, true, false).Limit(20).Find(&photos)

	processed := 0
	for _, p := range photos {
		// در این نسخه، از OCRText همون عکس استفاده می‌کنیم
		if p.OCRText != "" {
			nums := extractCardNumbers(p.OCRText)
			for _, num := range nums {
				var existing BankCard
				if err := ocr.DB.Where("target_id = ? AND card_number = ?",
					body.TargetID, num).First(&existing).Error; err != nil {
					card := BankCard{
						TargetID:   body.TargetID,
						CardNumber: num,
						BankName:   detectBank(num),
						Source:     "ocr",
						Confidence: 0.85,
						CreatedAt:  time.Now(),
					}
					ocr.DB.Create(&card)
				}
			}
		}
		now := time.Now()
		ocr.DB.Model(&p).Updates(map[string]interface{}{
			"ocr_done":         true,
			"ocr_processed_at": &now,
		})
		processed++
	}

	jsonRespond(w, 200, map[string]interface{}{
		"ok":                 true,
		"photos_total_cards": len(photos),
		"photos_processed":   processed,
	})
}

func (ocr *OCRProcessor) detectCardInPhoto(w http.ResponseWriter, r *http.Request) {
	vars := mux.Vars(r)
	photoID, err := strconv.ParseUint(vars["photoId"], 10, 32)
	if err != nil {
		jsonError(w, "invalid photo id", 400)
		return
	}

	var photo GalleryPhoto
	if err := ocr.DB.First(&photo, uint(photoID)).Error; err != nil {
		jsonError(w, "photo not found", 404)
		return
	}

	jsonRespond(w, 200, map[string]interface{}{
		"ok":            true,
		"photo_id":      photo.ID,
		"has_card_data": photo.HasCardData,
		"file_name":     photo.FileName,
		"ocr_text":      photo.OCRText,
		"ocr_done":      photo.OCRDone,
	})
}

// ==================== Card Number Extraction ====================

var cardRegex = regexp.MustCompile(`\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b`)

func extractCardNumbers(text string) []string {
	matches := cardRegex.FindAllString(text, -1)
	var numbers []string
	seen := map[string]bool{}

	for _, m := range matches {
		clean := strings.ReplaceAll(m, " ", "")
		clean = strings.ReplaceAll(clean, "-", "")
		if len(clean) == 16 && luhnValid(clean) && !seen[clean] {
			numbers = append(numbers, clean)
			seen[clean] = true
		}
	}
	return numbers
}

func luhnValid(num string) bool {
	sum := 0
	alt := false
	for i := len(num) - 1; i >= 0; i-- {
		n := int(num[i] - '0')
		if n < 0 || n > 9 {
			return false
		}
		if alt {
			n *= 2
			if n > 9 {
				n -= 9
			}
		}
		sum += n
		alt = !alt
	}
	return sum%10 == 0
}

// ==================== Bank Detection ====================

var banksByBin = map[string]string{
	"603799": "بانک ملی ایران",
	"589463": "بانک ملت",
	"610433": "بانک سپه",
	"958683": "بانک پاسارگاد",
	"627961": "بانک صنعت و معدن",
	"627353": "بانک پاسارگاد",
	"502908": "بانک توسعه صادرات",
	"502910": "بانک صادرات",
	"207177": "بانک صادرات",
	"622106": "بانک صادرات",
	"155907": "بانک صادرات",
	"639217": "بانک کارآفرین",
	"504172": "بانک مسکن",
	"606373": "بانک کشاورزی",
	"639346": "بانک سپه",
	"505406": "بانک توسعه تعاون",
	"504706": "بانک شهر",
	"505785": "بانک صنعت و معدن",
	"627884": "بانک مسکن",
	"501500": "بانک رفاه",
	"639799": "بانک حکمت ایرانیان",
	"627648": "بانک قرض الحسنه مهر ایران",
	"606216": "بانک قرض الحسنه رسالت",
	"612442": "بانک کشاورزی",
	"585983": "بانک ملت",
	"504214": "بانک توسعه تعاون",
	"621672": "بانک دی",
	"636214": "بانک آینده",
	"627412": "بانک اقتصاد نوین",
	"627381": "بانک انصار",
}

func detectBank(cardNumber string) string {
	if len(cardNumber) < 6 {
		return "بانک نامشخص"
	}
	prefix := cardNumber[:6]
	if bank, ok := banksByBin[prefix]; ok {
		return bank
	}
	return "بانک نامشخص"
}

func maskCardNumber(num string) string {
	if len(num) < 16 {
		return num
	}
	return num[:4] + "-" + num[4:8] + "-****-" + num[len(num)-4:]
}

// جلوگیری از warnings
var _ = maskCardNumber
