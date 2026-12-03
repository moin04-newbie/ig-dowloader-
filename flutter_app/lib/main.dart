import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:open_filex/open_filex.dart';
import 'package:share_plus/share_plus.dart';

import 'service.dart';

void main() => runApp(const InstaKeepApp());
const purple = Color(0xff613cf0);
const muted = Color(0xff6d6a80);

class InstaKeepApp extends StatelessWidget {
  const InstaKeepApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'InstaKeep',
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      colorScheme: ColorScheme.fromSeed(seedColor: purple),
      useMaterial3: true,
      scaffoldBackgroundColor: const Color(0xfffaf9ff),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: purple,
          foregroundColor: Colors.white,
          minimumSize: const Size.fromHeight(52),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
        ),
      ),
    ),
    home: const HomePage(),
  );
}

class HomePage extends StatefulWidget {
  const HomePage({super.key});
  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> with WidgetsBindingObserver {
  final service = InstaKeepService();
  final input = TextEditingController();
  late final Future<void> serverReady;
  LookupResult? result;
  List<SavedItem> saved = [];
  String? status;
  bool busy = false, loadingLibrary = true;
  String? downloading;
  int page = 0;
  Timer? cleanup;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    serverReady = service.loadServer();
    refresh();
    cleanup = Timer.periodic(const Duration(minutes: 1), (_) => refresh());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) refresh();
  }

  @override
  void dispose() {
    cleanup?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    input.dispose();
    service.dispose();
    super.dispose();
  }

  String readable(Object error) =>
      error.toString().replaceFirst('Exception: ', '');
  void notice(String text) {
    if (mounted)
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> refresh() async {
    try {
      final items = await service.library();
      if (mounted)
        setState(() {
          saved = items;
          loadingLibrary = false;
        });
    } catch (_) {
      if (mounted)
        setState(() {
          loadingLibrary = false;
        });
      notice('Could not load the library. Check device storage.');
    }
  }

  Future<void> find() async {
    if (busy) return;
    setState(() {
      busy = true;
      result = null;
      status = null;
    });
    try {
      await serverReady;
      final found = await service.resolve(input.text);
      if (mounted) setState(() => result = found);
    } on TimeoutException catch (_) {
      if (mounted)
        setState(() => status = 'The server took too long. Please try again.');
    } on SocketException catch (_) {
      if (mounted)
        setState(
          () => status = 'The download server could not be reached. Check your connection.',
        );
    } catch (e) {
      if (mounted) setState(() => status = readable(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> serverSettings() async {
    try {
      await serverReady;
      if (!mounted) return;
      final controller = TextEditingController(text: service.baseUrl);
      final value = await showDialog<String>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Server address'),
          content: TextField(
            controller: controller,
            keyboardType: TextInputType.url,
            decoration: const InputDecoration(
              hintText: 'https://your-server.example.com',
              helperText: 'Use your computer’s LAN address for local testing.',
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(context, controller.text),
              child: const Text('Save'),
            ),
          ],
        ),
      );
      if (value != null) {
        await service.setServer(value);
        if (mounted)
          setState(() {
            result = null;
          });
        notice('Server address saved.');
      }
    } catch (e) {
      notice(readable(e));
    }
  }

  Future<void> download(MediaItem item, String author) async {
    if (downloading != null) return;
    setState(() => downloading = item.token);
    try {
      await service.download(item, author);
      await refresh();
      notice('Saved to My library. Open or share it from there.');
    } catch (e) {
      notice('Could not save the file: ${readable(e)}');
    } finally {
      if (mounted) setState(() => downloading = null);
    }
  }

  Future<void> open(SavedItem item) async {
    try {
      final file = await service.fileFor(item);
      final outcome = await OpenFilex.open(file.path);
      if (outcome.type != ResultType.done) notice(outcome.message);
    } catch (_) {
      notice('Could not open this file.');
    }
  }

  Future<void> share(SavedItem item) async {
    try {
      final file = await service.fileFor(item);
      await Share.shareXFiles([
        XFile(file.path, name: item.filename),
      ], text: item.filename);
    } catch (_) {
      notice('Could not share this file.');
    }
  }

  Future<void> remove(SavedItem item) async {
    try {
      await service.delete(item);
      await refresh();
    } catch (_) {
      notice('Could not delete this file.');
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      backgroundColor: const Color(0xfffaf9ff),
      actions: [
        IconButton(
          tooltip: 'Server settings',
          onPressed: serverSettings,
          icon: const Icon(Icons.settings_outlined),
        ),
      ],
      title: Row(
        children: [
          Container(
            padding: const EdgeInsets.all(7),
            decoration: BoxDecoration(
              color: purple,
              borderRadius: BorderRadius.circular(10),
            ),
            child: const Icon(
              Icons.download_rounded,
              color: Colors.white,
              size: 22,
            ),
          ),
          const SizedBox(width: 9),
          const Text.rich(
            TextSpan(
              style: TextStyle(
                fontWeight: FontWeight.w800,
                fontSize: 23,
                color: Color(0xff19172b),
              ),
              children: [
                TextSpan(text: 'Insta'),
                TextSpan(
                  text: 'Keep',
                  style: TextStyle(color: purple),
                ),
              ],
            ),
          ),
        ],
      ),
    ),
    body: SafeArea(child: page == 0 ? home() : library()),
    bottomNavigationBar: NavigationBar(
      selectedIndex: page,
      onDestinationSelected: (index) {
        setState(() => page = index);
        if (index == 1) refresh();
      },
      destinations: const [
        NavigationDestination(
          icon: Icon(Icons.home_outlined),
          selectedIcon: Icon(Icons.home),
          label: 'Home',
        ),
        NavigationDestination(
          icon: Icon(Icons.collections_bookmark_outlined),
          selectedIcon: Icon(Icons.collections_bookmark),
          label: 'My library',
        ),
      ],
    ),
  );

  Widget home() => ListView(
    padding: const EdgeInsets.fromLTRB(20, 18, 20, 32),
    children: [
      const SizedBox(height: 12),
      const Center(
        child: Text(
          '✦  YOUR FAVORITES. WITH YOU.',
          style: TextStyle(
            color: purple,
            fontSize: 11,
            fontWeight: FontWeight.w800,
            letterSpacing: 1.2,
          ),
        ),
      ),
      const SizedBox(height: 20),
      const Text.rich(
        TextSpan(
          children: [
            TextSpan(text: 'Great moments.\n'),
            TextSpan(
              text: 'Yours to keep.',
              style: TextStyle(color: purple),
            ),
          ],
        ),
        textAlign: TextAlign.center,
        style: TextStyle(
          fontSize: 38,
          height: 1.12,
          letterSpacing: -1.5,
          fontWeight: FontWeight.w800,
        ),
      ),
      const SizedBox(height: 16),
      const Text(
        'Save the Instagram content you love.\nOne link for photos, videos, Reels, and more.',
        textAlign: TextAlign.center,
        style: TextStyle(color: muted, height: 1.5),
      ),
      const SizedBox(height: 28),
      card(
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text(
              'Find your media',
              style: TextStyle(fontSize: 19, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: input,
              keyboardType: TextInputType.url,
              maxLength: 2048,
              decoration: InputDecoration(
                counterText: '',
                prefixIcon: const Icon(Icons.link),
                hintText: 'Paste Instagram link…',
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                ),
                suffixIcon: IconButton(
                  tooltip: 'Paste',
                  icon: const Icon(Icons.content_paste),
                  onPressed: () async {
                    final data = await Clipboard.getData(Clipboard.kTextPlain);
                    if (data?.text != null)
                      input.text = data!.text!;
                    else
                      notice('Clipboard is empty.');
                  },
                ),
              ),
              onSubmitted: (_) => find(),
            ),
            const SizedBox(height: 14),
            FilledButton.icon(
              onPressed: busy ? null : find,
              icon: busy
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.search),
              label: Text(busy ? 'Finding media…' : 'Find media'),
            ),
            const SizedBox(height: 12),
            const Text(
              'Paste a direct link from a public Instagram account. Stories require a configured server session.',
              style: TextStyle(fontSize: 12, color: muted),
            ),
            if (status != null)
              Padding(
                padding: const EdgeInsets.only(top: 14),
                child: Text(
                  status!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ),
          ],
        ),
      ),
      if (result != null) ...[
        const SizedBox(height: 26),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            const Text(
              'Your media is ready',
              style: TextStyle(fontSize: 21, fontWeight: FontWeight.w800),
            ),
            TextButton(
              onPressed: () => setState(() {
                result = null;
                input.clear();
              }),
              child: const Text('Start again'),
            ),
          ],
        ),
        Text(
          '@${result!.author} · ${result!.items.length} files found · Links expire in 10 minutes',
          style: const TextStyle(color: muted, fontSize: 12),
        ),
        const SizedBox(height: 12),
        ...result!.items.asMap().entries.map(
          (entry) => resultCard(entry.value, entry.key),
        ),
      ],
      const SizedBox(height: 32),
      const Text(
        'From your feed to your files.',
        style: TextStyle(fontSize: 23, fontWeight: FontWeight.w800),
      ),
      const SizedBox(height: 12),
      const Text(
        '1. Copy a link from Instagram.\n2. Paste it here and find the media.\n3. Save it to your library and share it to your device.',
        style: TextStyle(color: muted, height: 1.8),
      ),
      const SizedBox(height: 20),
      const Text(
        'Only save media you own or have permission to download. Independent of Instagram and Meta.',
        style: TextStyle(color: muted, fontSize: 12),
      ),
    ],
  );
  Widget card(Widget child) => Container(
    padding: const EdgeInsets.all(18),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(18),
      border: Border.all(color: const Color(0xffe9e6f1)),
    ),
    child: child,
  );
  Widget resultCard(MediaItem item, int index) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: card(
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (item.preview.isNotEmpty)
            ClipRRect(
              borderRadius: BorderRadius.circular(10),
              child: Image.network(
                item.preview,
                height: 200,
                fit: BoxFit.contain,
                errorBuilder: (_, __, ___) => const SizedBox(
                  height: 80,
                  child: Icon(Icons.image_not_supported_outlined, color: muted),
                ),
              ),
            ),
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 10),
            child: Text(
              '${item.type == 'video' ? 'Video' : 'Photo'} · ${index + 1}',
              style: const TextStyle(fontWeight: FontWeight.w600),
            ),
          ),
          FilledButton.icon(
            onPressed: downloading == null
                ? () => download(item, result!.author)
                : null,
            icon: const Icon(Icons.download),
            label: Text(
              downloading == item.token ? 'Saving…' : 'Save to library',
            ),
          ),
        ],
      ),
    ),
  );
  Widget library() => ListView(
    padding: const EdgeInsets.all(20),
    children: [
      const Text(
        'My library',
        style: TextStyle(fontSize: 30, fontWeight: FontWeight.w800),
      ),
      const SizedBox(height: 8),
      const Text(
        'Files stay on this device for 10 days. Open or share a file to save a separate copy. Expired items are removed when you return to the app.',
        style: TextStyle(color: muted, height: 1.5),
      ),
      const SizedBox(height: 20),
      if (loadingLibrary)
        const Center(child: CircularProgressIndicator())
      else if (saved.isEmpty)
        const Text(
          'Your library is empty. Save a photo or video to see it here.',
          style: TextStyle(color: muted),
        )
      else
        ...saved.map(
          (item) => Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: card(
              Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (item.type == 'image')
                    FutureBuilder<File>(
                      future: service.fileFor(item),
                      builder: (context, snapshot) => snapshot.hasData
                          ? ClipRRect(
                              borderRadius: BorderRadius.circular(10),
                              child: Image.file(
                                snapshot.data!,
                                height: 180,
                                fit: BoxFit.contain,
                                errorBuilder: (_, __, ___) =>
                                    const Icon(Icons.broken_image),
                              ),
                            )
                          : const SizedBox.shrink(),
                    )
                  else
                    const Icon(
                      Icons.videocam_outlined,
                      size: 48,
                      color: purple,
                    ),
                  const SizedBox(height: 10),
                  Text(
                    item.filename,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontWeight: FontWeight.bold),
                  ),
                  Text(
                    '@${item.author} · ${item.created.toLocal().toString().split(' ').first}',
                    style: const TextStyle(color: muted, fontSize: 12),
                  ),
                  Wrap(
                    spacing: 8,
                    children: [
                      TextButton.icon(
                        onPressed: () => open(item),
                        icon: const Icon(Icons.open_in_new),
                        label: const Text('Open'),
                      ),
                      TextButton.icon(
                        onPressed: () => share(item),
                        icon: const Icon(Icons.share_outlined),
                        label: const Text('Share'),
                      ),
                      TextButton.icon(
                        onPressed: () => remove(item),
                        icon: const Icon(Icons.delete_outline),
                        label: const Text('Delete'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
    ],
  );
}
