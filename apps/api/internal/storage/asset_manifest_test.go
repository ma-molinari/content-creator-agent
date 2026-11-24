package storage

import (
	"encoding/json"
	"testing"

	"github.com/google/uuid"
	"github.com/stretchr/testify/require"
)

func TestUnsplashManifest(t *testing.T) {
	id := uuid.New()
	valid := "https://images.unsplash.com/photo-123-abc?ixid=tracking&w=1080"
	for _, version := range []int{1, 2, 3} {
		raw, _ := json.Marshal(map[string]string{"photo": valid, "old": "slides/" + id.String() + "/assets/old.png"})
		out, err := ValidateAssetManifest(raw, id, version)
		if version == 3 {
			require.NoError(t, err)
			require.Equal(t, valid, out["photo"])
		} else {
			require.Error(t, err)
		}
	}
	for _, invalid := range []string{
		"http://images.unsplash.com/photo-123?ixid=x",
		"https://images.unsplash.com.evil.test/photo-123?ixid=x",
		"https://images.unsplash.com@127.0.0.1/photo-123?ixid=x",
		"https://user@images.unsplash.com/photo-123?ixid=x",
		"https://images.unsplash.com:8443/photo-123?ixid=x",
		"https://images.unsplash.com/photo-123",
		"https://images.unsplash.com/photo-123?ixid=x#fragment",
		"https://images.unsplash.com/photo-123/../private?ixid=x",
		"https://images.unsplash.com/%70hoto-123?ixid=x",
	} {
		raw, _ := json.Marshal(map[string]string{"photo": invalid})
		_, err := ValidateAssetManifest(raw, id, 3)
		require.Error(t, err, invalid)
	}
}
