"""Build a private, reviewed display-media catalog from explicitly selected local files."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
from app.public_sources import PublicSource, _create_once
from app.tbm_media import MediaSnapshot, CatalogDocument, MAX_IMAGE_BYTES, MAX_CATALOG_BYTES, image_details, digest


def make_snapshot(entry, base_dir):
    fields = {'media_id', 'kind', 'source', 'caption', 'reviewed_by', 'reviewed_at', 'image_file', 'video_url'}
    if set(entry) - fields:
        raise ValueError('Unrecognized media manifest fields.')
    value = {k: entry[k] for k in ('media_id', 'kind', 'caption', 'reviewed_by', 'reviewed_at')}
    value.update(source=PublicSource.model_validate(entry['source']).model_dump(mode='json'),
                 image_base64=None, image_sha256=None, mime_type=None, width=None, height=None, video_url=None)
    if value['kind'] == 'image':
        if entry.get('video_url') is not None:
            raise ValueError('Image cannot also be a video link.')
        file = Path(base_dir) / entry['image_file']
        if file.is_symlink() or any(p.is_symlink() for p in file.parents):
            raise ValueError('Use a regular image file.')
        with file.open('rb') as stream:
            raw = stream.read(MAX_IMAGE_BYTES + 1)
        encoded = base64.b64encode(raw).decode('ascii')
        raw, mime, width, height = image_details(encoded)
        value.update(image_base64=encoded, image_sha256=hashlib.sha256(raw).hexdigest(),
                     mime_type=mime, width=width, height=height)
    elif value['kind'] == 'video_link':
        if entry.get('image_file') is not None:
            raise ValueError('Video links cannot reference local files.')
        value['video_url'] = entry['video_url']
    value['sha256'] = digest(value)
    return MediaSnapshot.model_validate(value)


def build_catalog(manifest, output):
    manifest, output = Path(manifest), Path(output)
    if output.is_symlink() or any(p.is_symlink() for p in output.parents):
        raise ValueError('Use a regular private destination.')
    resolved = output.resolve()
    if any((p / '.git').exists() for p in resolved.parents):
        raise ValueError('Media catalogs must stay outside Git.')
    with manifest.open('rb') as stream:
        data = stream.read(131073)
    if len(data) > 131072:
        raise ValueError('Manifest exceeds 128KiB.')
    entries = json.loads(data)
    if not isinstance(entries, list) or len(entries) > 32:
        raise ValueError('A catalog accepts at most 32 explicit media entries.')
    catalog = CatalogDocument(format_version='tbm-media-catalog-v1',
        items=[make_snapshot(entry, manifest.parent) for entry in entries])
    encoded = catalog.model_dump_json(indent=2).encode('utf-8')
    if len(encoded) > MAX_CATALOG_BYTES:
        raise ValueError('Catalog exceeds 8MiB.')
    output.parent.mkdir(parents=True, exist_ok=True)
    created = _create_once(output, encoded)
    return {'created': created, 'items': len(catalog.items), 'catalog_sha256': hashlib.sha256(encoded).hexdigest(),
            'network_called': False, 'database_written': False, 'images_reencoded': False}


def main():
    parser = argparse.ArgumentParser(description='검토된 이미지·영상 링크 목록 생성. 다운로드·AI 분석은 수행하지 않음.')
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = build_catalog(args.manifest, args.output)
    except Exception:
        parser.exit(2, '목록 생성 실패: 원본·크기·출처·이용 검토·출력 경로를 확인하세요. 기존 파일은 덮어쓰지 않습니다.\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
