import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'core/theme/theme.dart';
import 'providers/org_modules_provider.dart';
import 'routes/app_router.dart';
import 'services/auth_service.dart';
import 'services/org_date.dart';
import 'widgets/common/push_host.dart';

void main() async {
  // Request URLs and failed response bodies are logged with debugPrint, which
  // a release build would otherwise write to the device log.
  if (kReleaseMode) {
    debugPrint = (String? message, {int? wrapWidth}) {};
  }
  WidgetsFlutterBinding.ensureInitialized();

  // The IANA database behind every "today" default (`orgToday`).
  loadTimeZones();
  await AuthService().initialize();

  SystemChrome.setSystemUIOverlayStyle(
    const SystemUiOverlayStyle(
      statusBarColor: Colors.transparent,
      statusBarIconBrightness: Brightness.dark,
      systemNavigationBarColor: AppColors.surface,
      systemNavigationBarIconBrightness: Brightness.dark,
    ),
  );

  SystemChrome.setPreferredOrientations([
    DeviceOrientation.portraitUp,
    DeviceOrientation.portraitDown,
  ]);

  runApp(const ProviderScope(child: BottleCRMApp()));
}

/// LCRM - Main Application Widget
class BottleCRMApp extends ConsumerWidget {
  const BottleCRMApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final router = ref.watch(appRouterProvider);
    ref.watch(moduleOffListenerProvider);

    return MaterialApp.router(
      title: 'LCRM',
      debugShowCheckedModeBanner: false,

      // Theme
      theme: AppTheme.light,
      darkTheme: AppTheme.dark,
      themeMode: ThemeMode.light,

      // Router
      routerConfig: router,
      builder: (context, child) => PushHost(child: child ?? const SizedBox()),

      // Scroll behavior for smooth scrolling
      scrollBehavior: const MaterialScrollBehavior().copyWith(
        physics: const BouncingScrollPhysics(),
      ),
    );
  }
}
