package main

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"gorm.io/gorm"
)

const (
	templateDir   = "templates"
	outputDir     = "output"
	iconDir       = "icons"
	keystoreDir   = "keystore"
	keystoreFile  = "release.jks"
	keystoreAlias = "fishing"
)

type BuildConfig struct {
	PackageName string `json:"package_name"`
	AppName     string `json:"app_name"`
	VersionCode int    `json:"version_code"`
	VersionName string `json:"version_name"`
	IconPath    string `json:"icon_path"`
	ServerURL   string `json:"server_url"`
	Template    string `json:"template"`
	FileName    string `json:"file_name"`
	Caption     string `json:"caption"`
}

type BuildJob struct {
	ID        string    `json:"id"`
	Status    string    `json:"status"`
	Filename  string    `json:"filename"`
	Error     string    `json:"error"`
	CreatedAt time.Time `json:"created_at"`
}

type APKBuilder struct {
	DB *gorm.DB
}

func NewAPKBuilder(db *gorm.DB) *APKBuilder {
	return &APKBuilder{DB: db}
}

// ==================== Job Store (async builds) ====================

var (
	jobsMu sync.Mutex
	jobs   = map[string]*BuildJob{}
)

func pruneJobs() {
	cutoff := time.Now().Add(-2 * time.Hour)
	for id, j := range jobs {
		if j.CreatedAt.Before(cutoff) {
			delete(jobs, id)
		}
	}
}

func GetBuildJob(id string) (BuildJob, bool) {
	jobsMu.Lock()
	defer jobsMu.Unlock()
	j, ok := jobs[id]
	if !ok {
		return BuildJob{}, false
	}
	return *j, true
}

// StartBuild ساخت را در پس‌زمینه شروع می‌کند و فوراً job برمی‌گرداند
func (b *APKBuilder) StartBuild(config BuildConfig) *BuildJob {
	job := &BuildJob{ID: generateBuildID(), Status: "building", CreatedAt: time.Now()}

	jobsMu.Lock()
	pruneJobs()
	jobs[job.ID] = job
	jobsMu.Unlock()

	go func() {
		res, _ := b.buildWithID(&BuildJob{ID: job.ID, Status: "building", CreatedAt: job.CreatedAt}, config)
		jobsMu.Lock()
		jobs[job.ID] = res
		jobsMu.Unlock()
	}()

	return job
}

func failJob(job *BuildJob, msg string) (*BuildJob, error) {
	job.Status = "failed"
	job.Error = msg
	log.Printf("build %s FAILED: %s", job.ID, msg)
	return job, fmt.Errorf("%s", msg)
}

// ==================== Naming ====================

func sanitizeFile(s string) string {
	r := strings.NewReplacer("/", "_", "\\", "_", " ", "_", ":", "_", "\n", "", "\r", "")
	return r.Replace(s)
}

// sanitizeFileName اعمال قواعد نام امن برای فایل APK
func sanitizeFileName(name string) string {
	name = strings.TrimSpace(name)
	forbidden := []string{"/", "\\", ":", "*", "?", "\"", "<", ">", "|", "\n", "\r", "\t"}
	for _, ch := range forbidden {
		name = strings.ReplaceAll(name, ch, "_")
	}
	name = strings.ReplaceAll(name, " ", "_")
	for strings.Contains(name, "..") {
		name = strings.ReplaceAll(name, "..", "_")
	}
	name = strings.TrimSuffix(name, ".apk")
	name = strings.TrimSuffix(name, ".APK")

	if name == "" {
		return ""
	}
	runes := []rune(name)
	if len(runes) > 80 {
		name = string(runes[:80])
	}
	return name
}

func autoFileName(config BuildConfig, jobID string) string {
	pkg := sanitizeFileName(config.PackageName)
	if pkg == "" {
		pkg = "app"
	}
	jobShort := jobID
	if len(jobShort) > 8 {
		jobShort = jobShort[:8]
	}
	return fmt.Sprintf("%s_v%d_%s.apk", pkg, config.VersionCode, jobShort)
}

func buildFinalName(config BuildConfig, jobID string) string {
	if config.FileName != "" {
		name := sanitizeFileName(config.FileName)
		if name != "" {
			return name + ".apk"
		}
	}
	return autoFileName(config, jobID)
}

func uniqueFileName(name string) string {
	if _, err := os.Stat(filepath.Join(outputDir, name)); os.IsNotExist(err) {
		return name
	}
	base := strings.TrimSuffix(name, ".apk")
	for i := 2; i <= 1000; i++ {
		candidate := fmt.Sprintf("%s_%d.apk", base, i)
		if _, err := os.Stat(filepath.Join(outputDir, candidate)); os.IsNotExist(err) {
			return candidate
		}
	}
	return name
}

func generateBuildID() string {
	b := make([]byte, 8)
	if _, err := rand.Read(b); err != nil {
		return strconv.FormatInt(time.Now().UnixNano(), 16)
	}
	return hex.EncodeToString(b) + time.Now().Format("060102150405")
}

// ==================== Build ====================

var pkgRegex = regexp.MustCompile(`^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$`)

// Build همگام (برای استفاده‌ی مستقیم)
func (b *APKBuilder) Build(config BuildConfig) (*BuildJob, error) {
	job := &BuildJob{ID: generateBuildID(), Status: "building", CreatedAt: time.Now()}
	return b.buildWithID(job, config)
}

func (b *APKBuilder) buildWithID(job *BuildJob, config BuildConfig) (*BuildJob, error) {
	// پیش‌فرض‌ها
	if config.AppName == "" {
		config.AppName = "Game"
	}
	if config.PackageName == "" {
		config.PackageName = "com.fishing.app" + time.Now().Format("060102150405")
	}
	if config.VersionCode == 0 {
		config.VersionCode = int(time.Now().Unix() % 100000)
	}
	if config.VersionName == "" {
		config.VersionName = "1.0.0"
	}

	if !pkgRegex.MatchString(config.PackageName) {
		return failJob(job, "invalid package_name: "+config.PackageName)
	}

	if err := os.MkdirAll(outputDir, 0755); err != nil {
		return failJob(job, "output dir: "+err.Error())
	}
	if err := os.MkdirAll(iconDir, 0755); err != nil {
		return failJob(job, "icon dir: "+err.Error())
	}

	// strict mode فقط اگر template اسم مشخص داده شده باشه
	tmplPath, err := resolveTemplate(config.Template, strings.TrimSpace(config.Template) != "")
	if err != nil {
		return failJob(job, err.Error())
	}
	log.Printf("build %s using template %s", job.ID, tmplPath)

	workDir := filepath.Join(outputDir, "work_"+job.ID)
	if err := os.MkdirAll(workDir, 0755); err != nil {
		return failJob(job, "work dir: "+err.Error())
	}
	defer os.RemoveAll(workDir)

	// timeout ساخت: ۱۰ دقیقه (قبلاً ۱۲۰ ثانیه بود و APK بزرگ‌تر وسط کار کشته می‌شد)
	timeout := 600 * time.Second
	if Cfg != nil && Cfg.BuildTimeout > 0 {
		timeout = Cfg.BuildTimeout
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()

	out, err := exec.CommandContext(ctx, "apktool", "d", tmplPath, "-o", workDir, "-f").CombinedOutput()
	if err != nil {
		return failJob(job, "decompile: "+tail(string(out), 900))
	}

	if err := setRenamePackage(workDir, config.PackageName); err != nil {
		return failJob(job, "rename package: "+err.Error())
	}

	manifestPath := filepath.Join(workDir, "AndroidManifest.xml")
	manifest, err := os.ReadFile(manifestPath)
	if err != nil {
		return failJob(job, "manifest missing: "+err.Error())
	}
	content := string(manifest)
	content = replaceAttrValue(content, "android:versionCode", strconv.Itoa(config.VersionCode))
	content = replaceAttrValue(content, "android:versionName", config.VersionName)
	content = replaceLabel(content, config.AppName)
	if err := os.WriteFile(manifestPath, []byte(content), 0644); err != nil {
		return failJob(job, "write manifest: "+err.Error())
	}

	if config.IconPath != "" {
		iconSrc, err := resolveIcon(config.IconPath)
		if err != nil {
			return failJob(job, err.Error())
		}
		if err := applyIcon(workDir, iconSrc); err != nil {
			return failJob(job, "apply icon: "+err.Error())
		}
	}

	// تزریق server_config.json به assets
	if config.ServerURL != "" {
		if err := injectServerConfig(workDir, config.ServerURL); err != nil {
			log.Printf("warn: injectServerConfig: %v", err)
		}
	}

	unsignedAPK := filepath.Join(outputDir, "unsigned_"+job.ID+".apk")
	out, err = exec.CommandContext(ctx, "apktool", "b", workDir, "-o", unsignedAPK, "--use-aapt2").CombinedOutput()
	if err != nil {
		out, err = exec.CommandContext(ctx, "apktool", "b", workDir, "-o", unsignedAPK).CombinedOutput()
		if err != nil {
			return failJob(job, "rebuild: "+tail(string(out), 1200))
		}
	}

	alignedAPK := filepath.Join(outputDir, "aligned_"+job.ID+".apk")
	if out, err := exec.CommandContext(ctx, "zipalign", "-f", "-p", "4", unsignedAPK, alignedAPK).CombinedOutput(); err != nil {
		return failJob(job, "zipalign: "+tail(string(out), 600))
	}

	finalName := buildFinalName(config, job.ID)
	finalName = uniqueFileName(finalName)
	finalAPK := filepath.Join(outputDir, finalName)

	signMode, err := signAPK(alignedAPK, finalAPK)
	if err != nil {
		return failJob(job, "sign: "+err.Error())
	}

	// اگر jarsigner بود (v1 فقط) → zipalign دوباره
	if signMode == "jarsigner" {
		if out, err := exec.CommandContext(ctx, "zipalign", "-f", "-p", "4", finalAPK, finalAPK+".tmp").CombinedOutput(); err != nil {
			log.Printf("post-sign zipalign failed: %s", tail(string(out), 300))
		} else {
			os.Rename(finalAPK+".tmp", finalAPK)
		}
	}

	os.Remove(alignedAPK)
	os.Remove(unsignedAPK)

	var size int64
	if info, statErr := os.Stat(finalAPK); statErr == nil {
		size = info.Size()
	}

	if b.DB != nil {
		b.DB.Create(&APKVersion{
			VersionName: config.VersionName,
			VersionCode: config.VersionCode,
			PackageName: config.PackageName,
			FileName:    finalName,
			FilePath:    finalAPK,
			FileSize:    size,
			Caption:     config.Caption,
			CreatedAt:   time.Now(),
		})
	}

	job.Status = "completed"
	job.Filename = finalName
	log.Printf("build %s OK -> %s (%d bytes)", job.ID, finalName, size)
	return job, nil
}

// ==================== Keystore ====================

func getKeystorePass() string {
	if Cfg != nil && Cfg.KeystorePass != "" {
		return Cfg.KeystorePass
	}
	if v := os.Getenv("KEYSTORE_PASS"); v != "" {
		return v
	}
	return "fishing2024"
}

func (b *APKBuilder) EnsureKeystore() error {
	os.MkdirAll(templateDir, 0755)
	os.MkdirAll(outputDir, 0755)
	os.MkdirAll(iconDir, 0755)
	os.MkdirAll(keystoreDir, 0755)

	ksPath := filepath.Join(keystoreDir, keystoreFile)
	if _, err := os.Stat(ksPath); os.IsNotExist(err) {
		pass := getKeystorePass()
		cmd := exec.Command("keytool", "-genkeypair",
			"-keystore", ksPath,
			"-alias", keystoreAlias,
			"-keypass", pass,
			"-storepass", pass,
			"-keyalg", "RSA",
			"-keysize", "2048",
			"-validity", "10000",
			"-dname", "CN=Fishing, OU=Dev, O=Remote, L=City, S=State, C=IR",
		)
		out, err := cmd.CombinedOutput()
		if err != nil {
			return fmt.Errorf("keytool error: %v, output: %s", err, string(out))
		}
		log.Println("Keystore created")
	}
	return nil
}

// ==================== Template/Icon Resolution ====================

func resolveTemplate(name string, strict bool) (string, error) {
	entries, err := os.ReadDir(templateDir)
	if err != nil {
		return "", fmt.Errorf("template dir unreadable: %v", err)
	}
	if name != "" {
		exact := filepath.Join(templateDir, name)
		if st, err := os.Stat(exact); err == nil && !st.IsDir() {
			return exact, nil
		}
		low := strings.ToLower(name)
		// prefix match اول
		for _, e := range entries {
			if !e.IsDir() && strings.HasPrefix(strings.ToLower(e.Name()), low) {
				return filepath.Join(templateDir, e.Name()), nil
			}
		}
		// contains match
		for _, e := range entries {
			if !e.IsDir() && strings.Contains(strings.ToLower(e.Name()), low) {
				return filepath.Join(templateDir, e.Name()), nil
			}
		}
		if strict {
			return "", fmt.Errorf("template not found: %s", name)
		}
	}
	for _, e := range entries {
		if !e.IsDir() && strings.HasSuffix(strings.ToLower(e.Name()), ".apk") {
			return filepath.Join(templateDir, e.Name()), nil
		}
	}
	return "", fmt.Errorf("no template found")
}

func resolveIcon(p string) (string, error) {
	for _, c := range []string{p, filepath.Join(templateDir, p), filepath.Join(iconDir, p)} {
		if st, err := os.Stat(c); err == nil && !st.IsDir() {
			return c, nil
		}
	}
	return "", fmt.Errorf("icon not found: %s", p)
}

// ==================== Manifest Editing ====================

func setRenamePackage(workDir, pkg string) error {
	yml := filepath.Join(workDir, "apktool.yml")
	data, err := os.ReadFile(yml)
	if err != nil {
		return err
	}
	lines := strings.Split(string(data), "\n")
	found := false
	for i, l := range lines {
		if strings.HasPrefix(strings.TrimSpace(l), "renameManifestPackage:") {
			lines[i] = "renameManifestPackage: " + pkg
			found = true
			break
		}
	}
	if !found {
		lines = append(lines, "renameManifestPackage: "+pkg)
	}
	return os.WriteFile(yml, []byte(strings.Join(lines, "\n")), 0644)
}

var attrRegexCache = map[string]*regexp.Regexp{}

func replaceAttrValue(content, attr, value string) string {
	re, ok := attrRegexCache[attr]
	if !ok {
		re = regexp.MustCompile(regexp.QuoteMeta(attr) + `="[^"]*"`)
		attrRegexCache[attr] = re
	}
	return re.ReplaceAllString(content, attr+`="`+escapeXML(value)+`"`)
}

var labelRegex = regexp.MustCompile(`android:label="[^"]*"`)

func replaceLabel(content, appName string) string {
	escaped := escapeXML(appName)
	if labelRegex.MatchString(content) {
		return labelRegex.ReplaceAllString(content, `android:
