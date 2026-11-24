package jobs

import (
	"context"
	"strings"
	"testing"

	"content-creator-agent/internal/db"
	"github.com/stretchr/testify/require"
)

func TestValidateDocumentV3(t *testing.T) {
	doc := `{"schemaVersion":3,"postType":"single","palette":{"background":"#FFFFFF","text":"#000000","accent":"#000000"},"slides":[{"id":"s1","layout":"hero","background":{"type":"image","assetId":"photo"},"elements":[{"id":"t1","type":"text","role":"heading","content":"Olá","style":{"color":{"token":"text"},"size":"large"}}]}],"credits":{"photo":{"title":"Paisagem","creator":"Fotógrafa","sourceUrl":"https://commons.wikimedia.org/wiki/File:Example","license":"cc0","licenseUrl":"https://creativecommons.org/publicdomain/zero/1.0/"}}}`
	assets, err := validateDocumentV3([]byte(doc), db.PostTypeSingle, 1)
	require.NoError(t, err)
	require.Contains(t, assets, "photo")
	withFocal := strings.Replace(doc, `"assetId":"photo"`, `"assetId":"photo","focalBox":{"left":10,"top":20,"right":80,"bottom":90}`, 1)
	_, err = validateDocumentV3([]byte(withFocal), db.PostTypeSingle, 1)
	require.NoError(t, err)
	_, err = validateDocumentV3([]byte(strings.Replace(withFocal, `"right":80`, `"right":5`, 1)), db.PostTypeSingle, 1)
	require.Error(t, err)
	assets, err = validateStructuredDocumentVersion(context.Background(), documentStore{data: []byte(doc), contentType: "application/json"}, "test", db.PostTypeSingle, 1, 3)
	require.NoError(t, err)
	require.Contains(t, assets, "photo")

	unsplash := strings.NewReplacer(
		`"license":"cc0"`, `"license":"unsplash","creatorUrl":"https://unsplash.com/@ana?utm_source=postmind&utm_medium=referral"`,
		`https://commons.wikimedia.org/wiki/File:Example`, `https://unsplash.com/photos/abc?utm_source=postmind&utm_medium=referral`,
		`https://creativecommons.org/publicdomain/zero/1.0/`, `https://unsplash.com/license`,
	).Replace(doc)
	_, err = validateDocumentV3([]byte(unsplash), db.PostTypeSingle, 1)
	require.NoError(t, err)
	_, err = validateDocumentV3([]byte(strings.Replace(unsplash, "https://unsplash.com/@ana", "https://evil.test/@ana", 1)), db.PostTypeSingle, 1)
	require.Error(t, err)
	for _, invalid := range []string{
		strings.Replace(doc, `"photo":{"title"`, `"other":{"title"`, 1),
		strings.Replace(doc, `https://commons.wikimedia.org/wiki/File:Example`, `javascript:alert(1)`, 1),
		strings.Replace(doc, `"license":"cc0"`, `"license":"by-nc"`, 1),
		strings.Replace(doc, `"assetId":"photo"`, `"assetId":"../other"`, 1),
	} {
		_, err := validateDocumentV3([]byte(invalid), db.PostTypeSingle, 1)
		require.Error(t, err)
	}
}
