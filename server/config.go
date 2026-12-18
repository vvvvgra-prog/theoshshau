package main

import (
	"os"
	"time"
)

type Config struct {
	Port             string
	DBPath           string
	PublicURL        string
	DeviceSecret     string
	APIKey           string
	KeystorePass     string
	AllowedOrigins   string
	RedisURL         string
	AdminUser        string
	AdminPass        string
	LogLevel         string
	BuildTimeout     time.Duration
	RateLimitEnabled bool
}

func LoadConfig() *Config {
	bt, err := time.ParseDuration(getEnv("BUILD_TIMEOUT", "120s"))
	if err != nil {
		bt = 120 * time.Second
	}
	return &Config{
		Port:             getEnv("PORT", "8080"),
		DBPath:           getEnv("DB_PATH", "fishing.db"),
		PublicURL:        getEnv("PUBLIC_URL", "http://localhost:8080"),
		DeviceSecret:     getEnv("DEVICE_SECRET", ""),
		APIKey:           getEnv("API_KEY", ""),
		KeystorePass:     getEnv("KEYSTORE_PASS", "fishing2024"),
		AllowedOrigins:   getEnv("ALLOWED_ORIGINS", "*"),
		RedisURL:         getEnv("REDIS_URL", ""),
		AdminUser:        getEnv("ADMIN_USER", "admin"),
		AdminPass:        getEnv("ADMIN_PASS", "admin123"),
		LogLevel:         getEnv("LOG_LEVEL", "info"),
		BuildTimeout:     bt,
		RateLimitEnabled: getEnv("RATE_LIMIT", "true") == "true",
	}
}

func getEnv(key, fallback string) string {
	if val := os.Getenv(key); val != "" {
		return val
	}
	return fallback
}
