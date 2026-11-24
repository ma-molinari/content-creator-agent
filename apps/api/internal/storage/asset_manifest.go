package storage

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"regexp"
	"strings"

	"github.com/google/uuid"
)

const MaxAssetManifestBytes int64 = 64 * 1024

var assetIDPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$`)

// IsUnsplashImageURL permits only tracked image URLs on the Unsplash CDN.
func IsUnsplashImageURL(value string) bool {
	u, err := url.Parse(value)
	if err != nil || len(value) > 2048 || u.Scheme != "https" || u.Host != "images.unsplash.com" || u.User != nil || u.Fragment != "" {
		return false
	}
	return regexp.MustCompile(`^/photo-[A-Za-z0-9-]+$`).MatchString(u.Path) && u.RawPath == "" && u.Query().Get("ixid") != ""
}

// ValidateAssetManifest permits job-owned S3 keys and, in V3, tracked Unsplash URLs.
func ValidateAssetManifest(raw []byte, jobID uuid.UUID, schemaVersion int) (map[string]string, error) {
	var sources map[string]string
	if int64(len(raw)) > MaxAssetManifestBytes || json.Unmarshal(raw, &sources) != nil || sources == nil || len(sources) > 240 {
		return nil, errors.New("invalid asset manifest")
	}
	prefix := fmt.Sprintf("slides/%s/assets/", jobID)
	for id, key := range sources {
		if !assetIDPattern.MatchString(id) {
			return nil, errors.New("invalid asset manifest")
		}
		if schemaVersion == 3 && IsUnsplashImageURL(key) {
			continue
		}
		expected := prefix + id + "."
		ext := strings.TrimPrefix(key, expected)
		if !strings.HasPrefix(key, expected) || (ext != "jpg" && ext != "png" && ext != "webp") {
			return nil, errors.New("invalid asset manifest")
		}
	}
	return sources, nil
}
