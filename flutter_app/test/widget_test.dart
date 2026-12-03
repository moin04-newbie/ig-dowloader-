import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:instakeep/service.dart';

void main() {
  test('normalizes a direct Instagram link', () {
    final service = InstaKeepService();
    expect(service.normalizeLink('instagram.com/reel/abc123/'),
        'https://instagram.com/reel/abc123/');
    expect(
        () => service.normalizeLink('example.com/reel/abc'), throwsException);
    service.dispose();
  });
  test('resolves media through the configured server', () async {
    final service = InstaKeepService(client: MockClient((request) async {
      expect(request.url.path, '/api/resolve');
      expect(jsonDecode(request.body)['url'], 'https://instagram.com/p/abc/');
      return http.Response(
          jsonEncode({
            'author': 'creator',
            'items': [
              {
                'type': 'image',
                'filename': 'photo.jpg',
                'token': 'signed',
                'preview': ''
              }
            ]
          }),
          200);
    }));
    service.baseUrl = 'https://example.com';
    final result = await service.resolve('instagram.com/p/abc/');
    expect(result.author, 'creator');
    expect(result.items.single.filename, 'photo.jpg');
    service.dispose();
  });
}
