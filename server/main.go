package main

import (
	"context"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"
)

var Cfg *Config

func main() {
	Cfg = LoadConfig()

	InitDatabase(Cfg)

	DB.Model(&Target{}).Where("status = ?", StatusOnline).
		Updates(map[string]interface{}{"status": StatusOffline})
	log.Println("🔄 Stale targets marked offline")

	hub := NewHub()
	go hub.Run()

	api := &API{Hub: hub, DB: DB}
	builder := NewAPKBuilder(DB)
	ocr := NewOCRProcessor(DB)
	alerts := NewAlertManager(DB, hub)
	webGallery := NewWebGallery(DB)
	webhookMgr := NewWebhookManager(DB)

	if err := builder.EnsureKeystore(); err != nil {
		log.Fatal("❌ Keystore init failed: ", err)
	}

	mux := SetupRoutes(api)
	SetupAPKRoutes(mux, api, builder)
	SetupOCRRoutes(mux, ocr)
	SetupAlertRoutes(mux, alerts)
	SetupWebGalleryRoutes(mux, webGallery)
	SetupWebhookRoutes(mux, webhookMgr)
	SetupAdminRoutes(mux)

	mux.HandleFunc("/health", func(w http.ResponseWriter, r *http.Request) {
		jsonRespond(w, 200, map[string]interface{}{
			"status":    "ok",
			"timestamp": time.Now().Format(time.RFC3339),
		})
	}).Methods("GET")

	var handler http.Handler = mux
	handler = recoveryMiddleware(handler)
	handler = apiKeyMiddleware(handler)
	handler = corsMiddleware(handler)

	addr := ":" + Cfg.Port
	log.Println("🎣 Fishing Remote Server v3.0")
	log.Printf("📡 WebSocket: ws://0.0.0.0%s/ws", addr)
	log.Printf("🌐 API: http://0.0.0.0%s/api", addr)
	log.Printf("🖼️ Gallery: http://0.0.0.0%s/gallery", addr)
	log.Printf("📦 APK: http://0.0.0.0%s/api/apk", addr)
	log.Printf("🔧 Admin: http://0.0.0.0%s/admin", addr)

	srv := &http.Server{
		Addr:              addr,
		Handler:           handler,
		ReadTimeout:       30 * time.Second,
		WriteTimeout:      180 * time.Second,
		IdleTimeout:       120 * time.Second,
		ReadHeaderTimeout: 10 * time.Second,
	}

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, os.Interrupt, syscall.SIGTERM)

	go func() {
		<-sigCh
		log.Println("🛑 Shutting down...")
		ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
		defer cancel()
		hub.Shutdown()
		if err := srv.Shutdown(ctx); err != nil {
			logErrorf("HTTP shutdown error: %v", err)
		}
	}()

	if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
		log.Fatal("❌ Server failed: ", err)
	}
	log.Println("✅ Shutdown complete")
}
