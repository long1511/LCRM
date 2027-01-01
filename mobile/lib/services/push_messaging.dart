/// A push as the app sees it: what the banner says and where a tap goes.
class PushMessage {
  const PushMessage({this.title, this.body, this.link});

  final String? title;
  final String? body;

  /// The record path the server sends (`/leads/<id>`). Never navigated to
  /// as-is: `AppNotification.destinationFor` parses it.
  final String? link;
}

/// Whether the user has let the app show notifications.
enum PushPermission { notDetermined, granted, denied }

/// The seam a push provider plugs into. This build ships none (Firebase was
/// removed), so [instance] stays [NoPushMessaging] and push UI hides itself;
/// tests install fakes here.
abstract class PushMessaging {
  static PushMessaging instance = const NoPushMessaging();

  bool get supported;
  Future<PushPermission> permission();
  Future<PushPermission> requestPermission();

  /// This device's FCM token, or null when there is none. Callers must never
  /// log it.
  Future<String?> token();
  Future<void> deleteToken();
  Stream<String> get onTokenRefresh;
  Stream<PushMessage> get onForeground;
  Stream<PushMessage> get onOpened;

  /// The push that cold-started the app, if one did.
  Future<PushMessage?> initialMessage();
}

class NoPushMessaging implements PushMessaging {
  const NoPushMessaging();

  @override
  bool get supported => false;
  @override
  Future<PushPermission> permission() async => PushPermission.denied;
  @override
  Future<PushPermission> requestPermission() async => PushPermission.denied;
  @override
  Future<String?> token() async => null;
  @override
  Future<void> deleteToken() async {}
  @override
  Stream<String> get onTokenRefresh => const Stream.empty();
  @override
  Stream<PushMessage> get onForeground => const Stream.empty();
  @override
  Stream<PushMessage> get onOpened => const Stream.empty();
  @override
  Future<PushMessage?> initialMessage() async => null;
}
