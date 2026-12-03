import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';

const apiBase = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://10.0.2.2:8000',
);

class MediaItem {
  final String type, filename, token, preview;
  MediaItem.fromJson(Map<String, dynamic> json)
    : type = json['type'] as String,
      filename = json['filename'] as String,
      token = json['token'] as String,
      preview = (json['preview'] as String?) ?? '';
}

class LookupResult {
  final String author;
  final List<MediaItem> items;
  LookupResult(this.author, this.items);
}

class SavedItem {
  final String id, filename, type, author;
  final DateTime created;
  SavedItem(this.id, this.filename, this.type, this.author, this.created);
  SavedItem.fromJson(Map<String, dynamic> json)
    : id = json['id'] as String,
      filename = json['filename'] as String,
      type = json['type'] as String,
      author = json['author'] as String,
      created = DateTime.parse(json['created'] as String);
  Map<String, dynamic> toJson() => {
    'id': id,
    'filename': filename,
    'type': type,
    'author': author,
    'created': created.toIso8601String(),
  };
}

class InstaKeepService {
  final http.Client client;
  String baseUrl = apiBase;
  InstaKeepService({http.Client? client}) : client = client ?? http.Client();
  Uri endpoint(String path, [Map<String, String>? query]) {
    final base = Uri.parse(baseUrl);
    if (!base.hasScheme ||
        !base.hasAuthority ||
        !['http', 'https'].contains(base.scheme)) {
      throw Exception('Set a valid API_BASE_URL when building the app.');
    }
    return base.replace(
      path: '${base.path.replaceAll(RegExp(r"/$"), "")}$path',
      queryParameters: query,
    );
  }

  String normalizeLink(String value) {
    var link = value.trim();
    if (!RegExp(r'^https?://', caseSensitive: false).hasMatch(link))
      link = 'https://$link';
    final uri = Uri.tryParse(link);
    if (uri == null ||
        !['http', 'https'].contains(uri.scheme) ||
        ![
          'instagram.com',
          'www.instagram.com',
          'm.instagram.com',
        ].contains(uri.host.toLowerCase()) ||
        uri.userInfo.isNotEmpty ||
        uri.hasPort ||
        link.length > 2048 ||
        !RegExp(r'^/(p|reel|reels|tv|stories)/').hasMatch(uri.path)) {
      throw Exception(
        'Paste a direct Instagram post, Reel, Story or Highlight link.',
      );
    }
    return uri.toString();
  }

  Future<LookupResult> resolve(String link) async {
    final response = await client
        .post(
          endpoint('/api/resolve'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'url': normalizeLink(link)}),
        )
        .timeout(const Duration(seconds: 120));
    final dynamic data;
    try {
      data = jsonDecode(response.body);
    } catch (_) {
      throw Exception('The server returned an unexpected response.');
    }
    if (response.statusCode != 200)
      throw Exception(
        data is Map && data['detail'] is String
            ? data['detail']
            : 'Could not find this media. Please try again.',
      );
    final items = (data['items'] as List)
        .map((item) => MediaItem.fromJson(item as Map<String, dynamic>))
        .toList();
    if (items.isEmpty)
      throw Exception('No available media was found for this link.');
    return LookupResult(data['author'] as String, items);
  }

  Future<Directory> directory() async {
    final root = await getApplicationDocumentsDirectory();
    final dir = Directory(
      '${root.path}${Platform.pathSeparator}instakeep_library',
    );
    await dir.create(recursive: true);
    return dir;
  }

  Future<void> loadServer() async {
    final dir = await directory();
    final file = File('${dir.path}${Platform.pathSeparator}server.txt');
    if (await file.exists()) baseUrl = (await file.readAsString()).trim();
  }

  Future<void> setServer(String value) async {
    final uri = Uri.tryParse(value.trim());
    if (uri == null ||
        !['http', 'https'].contains(uri.scheme) ||
        !uri.hasAuthority ||
        uri.userInfo.isNotEmpty ||
        uri.hasQuery ||
        uri.hasFragment) {
      throw Exception(
        'Enter a valid server address, such as https://example.com.',
      );
    }
    final dir = await directory();
    await File('${dir.path}${Platform.pathSeparator}server.txt')
        .writeAsString(uri.toString());
    baseUrl = uri.toString();
  }

  Future<File> fileFor(SavedItem item) async =>
      File('${(await directory()).path}${Platform.pathSeparator}${item.id}');
  Future<List<SavedItem>> library() async {
    final dir = await directory();
    final index = File('${dir.path}${Platform.pathSeparator}index.json');
    if (!await index.exists()) return [];
    final entries = (jsonDecode(await index.readAsString()) as List)
        .map((e) => SavedItem.fromJson(e as Map<String, dynamic>))
        .toList();
    final keep = <SavedItem>[];
    for (final item in entries) {
      final file = await fileFor(item);
      if (DateTime.now().difference(item.created) >= const Duration(days: 10)) {
        if (await file.exists()) await file.delete();
      } else if (await file.exists()) {
        keep.add(item);
      }
    }
    if (keep.length != entries.length) await writeIndex(keep);
    return keep;
  }

  Future<void> writeIndex(List<SavedItem> items) async {
    final dir = await directory();
    await File('${dir.path}${Platform.pathSeparator}index.json').writeAsString(
      jsonEncode(items.map((e) => e.toJson()).toList()),
      flush: true,
    );
  }

  Future<SavedItem> download(MediaItem item, String author) async {
    final request = http.Request(
      'GET',
      endpoint('/api/download', {'token': item.token}),
    );
    final response = await client
        .send(request)
        .timeout(const Duration(seconds: 120));
    if (response.statusCode != 200) {
      final body = await response.stream.bytesToString();
      try {
        final data = jsonDecode(body);
        if (data is Map && data['detail'] is String)
          throw Exception(data['detail']);
      } on FormatException catch (_) {}
      throw Exception(
        'Could not download the file. Try resolving the link again.',
      );
    }
    final extension = item.filename
        .split('.')
        .last
        .replaceAll(RegExp(r'[^A-Za-z0-9]'), '');
    final saved = SavedItem(
      '${DateTime.now().microsecondsSinceEpoch}.$extension',
      item.filename,
      item.type,
      author,
      DateTime.now(),
    );
    final file = await fileFor(saved);
    try {
      final sink = file.openWrite();
      try {
        await sink.addStream(
          response.stream.timeout(const Duration(seconds: 120)),
        );
      } finally {
        await sink.close();
      }
      final items = await library();
      await writeIndex([saved, ...items]);
      return saved;
    } catch (_) {
      if (await file.exists()) await file.delete();
      rethrow;
    }
  }

  Future<void> delete(SavedItem item) async {
    final items = await library();
    await writeIndex(items.where((e) => e.id != item.id).toList());
    final file = await fileFor(item);
    if (await file.exists()) await file.delete();
  }

  void dispose() => client.close();
}
