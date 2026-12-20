package dev.skwix.tgws

import android.graphics.RuntimeShader
import android.os.Build
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ShaderBrush
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlin.math.sin
import kotlin.random.Random

private data class Star(val x: Float, val y: Float, val depth: Float, val phase: Float, val size: Float)

@Composable
fun GalaxyBackground(dark: Boolean, animated: Boolean, page: Int) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val shader = remember(context) {
        if (Build.VERSION.SDK_INT >= 33) runCatching {
            RuntimeShader(context.resources.openRawResource(R.raw.galaxy).bufferedReader().use { it.readText() })
        }.getOrNull() else null
    }
    val stars = remember {
        val random = Random(1443)
        List(165) { Star(random.nextFloat(), random.nextFloat(), random.nextFloat(), random.nextFloat() * 6.28f, random.nextFloat()) }
    }
    var elapsed by remember { mutableFloatStateOf(0f) }
    var depth by remember { mutableFloatStateOf(0.11f) }
    val warp = remember { Animatable(0f) }
    var previousPage by remember { mutableIntStateOf(page) }

    LaunchedEffect(lifecycle, animated) {
        if (animated) lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            var lastFrame = 0L
            while (true) withFrameNanos { frame ->
                if (lastFrame != 0L) {
                    val delta = ((frame - lastFrame) / 1_000_000_000f).coerceIn(0f, 0.1f)
                    elapsed += delta
                    depth = (depth + delta * (0.035f + warp.value * 0.25f)) % 1f
                }
                lastFrame = frame
            }
        }
    }
    LaunchedEffect(page, animated) {
        if (page != previousPage && animated) {
            warp.snapTo(0.8f)
            warp.animateTo(0f, tween(650))
        } else warp.snapTo(0f)
        previousPage = page
    }
    Canvas(Modifier.fillMaxSize()) {
        if (Build.VERSION.SDK_INT >= 33 && shader != null && size.height > 0) {
            shader.setFloatUniform("resolution", size.width, size.height)
            shader.setFloatUniform("elapsed", elapsed)
            shader.setFloatUniform("depth", depth)
            shader.setFloatUniform("warp", warp.value)
            shader.setFloatUniform("lightTheme", if (dark) 0f else 1f)
            drawRect(ShaderBrush(shader))
        } else {
            drawRect(if (dark) Color(0xFF080C14) else Color(0xFFEFEFFA))
            val center = Offset(size.width * 0.5f, size.height * 0.36f)
            val tint = if (dark) Color(0xFFE2DFFF) else Color(0xFF504C81)
            for (star in stars) {
                val distance = (star.depth + depth) % 1f
                val direction = Offset(star.x * size.width, star.y * size.height) - center
                val point = center + direction * (0.15f + 1.12f * distance)
                val opacity = (distance * 6f).coerceAtMost(1f) * ((1f - distance) * 5f).coerceAtMost(1f) *
                    (0.12f + star.depth * 0.48f) * (0.75f + 0.25f * sin(elapsed * 0.54f + star.phase))
                val radius = (0.45f + star.size * 1.1f).dp.toPx()
                if (warp.value > 0.03f) {
                    drawLine(tint, point - direction * (warp.value * 0.15f), point, radius, alpha = opacity)
                } else drawCircle(tint, radius, point, alpha = opacity)
            }
        }
    }
}
