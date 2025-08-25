import streamlit as st
import subprocess
import os
import tempfile
import shutil
from pathlib import Path
import time
import json

def check_ffmpeg():
    """Check if FFmpeg is installed and accessible"""
    try:
        result = subprocess.run(['ffmpeg', '-version'], 
                              capture_output=True, text=True, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def get_video_info(file_path):
    """Get basic video information using ffprobe"""
    try:
        cmd = [
            'ffprobe', '-v', 'quiet', '-print_format', 'json', 
            '-show_format', '-show_streams', str(file_path)
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        info = json.loads(result.stdout)
        
        # Extract basic info
        format_info = info.get('format', {})
        duration = float(format_info.get('duration', 0))
        size = int(format_info.get('size', 0))
        
        # Find video stream info
        video_stream = None
        for stream in info.get('streams', []):
            if stream.get('codec_type') == 'video':
                video_stream = stream
                break
        
        return {
            'duration': duration,
            'size': size,
            'format': format_info.get('format_name', 'Unknown'),
            'codec': video_stream.get('codec_name', 'Unknown') if video_stream else 'Unknown',
            'resolution': f"{video_stream.get('width', '?')}x{video_stream.get('height', '?')}" if video_stream else 'Unknown',
            'bitrate': video_stream.get('bit_rate', 'Unknown') if video_stream else 'Unknown'
        }
    except Exception as e:
        st.error(f"Error getting video info: {str(e)}")
        return None

def convert_mkv_to_mp4(input_path, output_path, quality='medium', target_size_gb=None, progress_callback=None):
    """Convert MKV to MP4 using FFmpeg with optional size targeting"""
    
    # Quality presets
    quality_settings = {
        'ultra_high': ['-crf', '15', '-preset', 'veryslow'],
        'high': ['-crf', '18', '-preset', 'slow'],
        'medium': ['-crf', '23', '-preset', 'medium'],
        'fast': ['-crf', '28', '-preset', 'fast'],
        'ultra_fast': ['-crf', '35', '-preset', 'ultrafast'],
        'copy': ['-c', 'copy']  # Just container change, no re-encoding
    }
    
    cmd = ['ffmpeg', '-i', str(input_path), '-y']  # -y to overwrite output file
    
    if quality == 'copy':
        # Just copy streams (fastest, but only works if codecs are compatible)
        cmd.extend(quality_settings[quality])
    else:
        # Re-encode video
        cmd.extend([
            '-c:v', 'libx264',  # Video codec
            '-c:a', 'aac',      # Audio codec
            '-movflags', '+faststart'  # Optimize for web playback
        ])
        
        # Add quality settings
        cmd.extend(quality_settings.get(quality, quality_settings['medium']))
        
        # If target size is specified, calculate bitrate
        if target_size_gb:
            try:
                # Get video duration for bitrate calculation
                probe_cmd = ['ffprobe', '-v', 'quiet', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(input_path)]
                duration_result = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
                duration = float(duration_result.stdout.strip())
                
                # Calculate target bitrate (leaving space for audio)
                target_size_bits = target_size_gb * 8 * 1024**3  # Convert GB to bits
                audio_bitrate_bps = 128 * 1000  # 128 kbps audio
                video_bitrate_bps = (target_size_bits / duration) - audio_bitrate_bps
                video_bitrate_kbps = int(video_bitrate_bps / 1000)
                
                if video_bitrate_kbps > 0:
                    cmd.extend(['-b:v', f'{video_bitrate_kbps}k', '-maxrate', f'{int(video_bitrate_kbps * 1.2)}k', '-bufsize', f'{int(video_bitrate_kbps * 2)}k'])
                    if progress_callback:
                        progress_callback(f"Target bitrate: {video_bitrate_kbps} kbps")
            except:
                if progress_callback:
                    progress_callback("Could not calculate target bitrate, using quality preset")
    
    cmd.append(str(output_path))
    
    try:
        # Start the conversion process
        process = subprocess.Popen(
            cmd, 
            stdout=subprocess.PIPE, 
            stderr=subprocess.PIPE, 
            universal_newlines=True
        )
        
        # Monitor progress (basic implementation)
        while process.poll() is None:
            if progress_callback:
                progress_callback("Converting... Please wait for large files")
            time.sleep(2)
        
        # Check if conversion was successful
        if process.returncode == 0:
            return True, "Conversion completed successfully!"
        else:
            error_output = process.stderr.read()
            return False, f"Conversion failed: {error_output}"
            
    except Exception as e:
        return False, f"Error during conversion: {str(e)}"

def format_file_size(size_bytes):
    """Format file size in human readable format"""
    if size_bytes == 0:
        return "0B"
    
    size_names = ["B", "KB", "MB", "GB", "TB"]
    import math
    i = int(math.floor(math.log(size_bytes, 1024)))
    p = math.pow(1024, i)
    s = round(size_bytes / p, 2)
    return f"{s} {size_names[i]}"

def get_file_size_gb(file_path):
    """Get file size in GB"""
    size_bytes = os.path.getsize(file_path)
    return size_bytes / (1024**3)

def main():
    st.set_page_config(
        page_title="MKV to MP4 Converter - 36GB Support",
        page_icon="🎬",
        layout="wide"
    )
    
    st.title("🎬 MKV to MP4 Video Converter")
    st.markdown("Convert your MKV files to MP4 format. **Supports files up to 36GB+**")
    
    # File size limitation warning
    st.markdown("""
    <div style="background-color: #fff3cd; color: #856404; padding: 1rem; border-radius: 0.5rem; border-left: 4px solid #ffc107; margin-bottom: 1rem;">
    <h4>⚠️ File Size Limitation</h4>
    <p><strong>Streamlit Upload Limit:</strong> 200MB (cannot be changed)</p>
    <p><strong>For 36GB+ files, use the Local File Path option below</strong></p>
    </div>
    """, unsafe_allow_html=True)
    
    # Check if FFmpeg is available
    if not check_ffmpeg():
        st.error("❌ FFmpeg is not installed or not found in PATH")
        st.markdown("""
        **To use this converter, you need to install FFmpeg:**
        - **Windows**: Download from https://ffmpeg.org/ and add to PATH
        - **macOS**: `brew install ffmpeg`
        - **Linux**: `sudo apt install ffmpeg` (Ubuntu/Debian) or `sudo yum install ffmpeg` (RHEL/CentOS)
        """)
        return
    
    st.success("✅ FFmpeg is available")
    
    # File input method selection
    st.subheader("📁 File Input Method")
    input_method = st.radio(
        "Choose how to provide your MKV file:",
        ["Upload File (≤200MB)", "Local File Path (36GB+)"],
        help="Upload is limited to 200MB. Use file path for larger files (36GB+)."
    )
    
    temp_input_path = None
    file_name = None
    file_size_gb = 0
    file_path = None  # Initialize file_path variable
    
    if input_method == "Upload File (≤200MB)":
        st.subheader("📤 Upload MKV File")
        uploaded_file = st.file_uploader(
            "Choose an MKV file (max 200MB due to Streamlit limitation)", 
            type=['mkv'],
            help="Streamlit has a built-in 200MB upload limit that cannot be changed"
        )
        
        if uploaded_file is not None:
            # Save uploaded file temporarily
            with tempfile.NamedTemporaryFile(delete=False, suffix='.mkv') as tmp_file:
                tmp_file.write(uploaded_file.getvalue())
                temp_input_path = tmp_file.name
                file_name = uploaded_file.name
                file_size_gb = len(uploaded_file.getvalue()) / (1024**3)
    
    else:  # Local File Path
        st.subheader("📂 Local File Path Input")
        st.markdown("""
        **Instructions for 36GB+ files:**
        1. Place your MKV file in an accessible location on your computer
        2. Copy the full file path (right-click → Copy Path, or use terminal commands)
        3. Paste the path in the input below
        
        **Path Examples:**
        - **macOS/Linux:** `/Users/username/Videos/large_video.mkv`
        - **Windows:** `C:\\Videos\\large_video.mkv`
        """)
        
        file_path = st.text_input(
            "Enter full path to your MKV file:",
            placeholder="/Users/username/Videos/large_video.mkv",
            help="Make sure the file path is complete and the file exists"
        )
        
        if file_path:
            if os.path.exists(file_path) and file_path.lower().endswith('.mkv'):
                temp_input_path = file_path
                file_name = os.path.basename(file_path)
                file_size_gb = get_file_size_gb(file_path)
                st.success(f"✅ File found: {file_name}")
            elif file_path:
                if not file_path.lower().endswith('.mkv'):
                    st.error("❌ File must be an MKV file (.mkv extension)")
                else:
                    st.error(f"❌ File not found: {file_path}")
    
    # Process the file if we have a valid path
    if temp_input_path and file_name:
        # Display file information
        st.markdown(f"""
        <div style="background-color: #f0f2f6; padding: 1rem; border-radius: 0.5rem; margin: 1rem 0;">
        <h4>📊 File Information</h4>
        <p><strong>Name:</strong> {file_name}</p>
        <p><strong>Size:</strong> {file_size_gb:.2f} GB</p>
        <p><strong>Method:</strong> {input_method}</p>
        </div>
        """, unsafe_allow_html=True)
        
        # Check file size requirements
        if input_method == "Local File Path (36GB+)" and file_size_gb < 1.0:
            st.warning(f"⚠️ File size ({file_size_gb:.2f} GB) is quite small. This tool is optimized for large files (36GB+)")
        elif file_size_gb >= 36.0:
            st.info(f"🎯 Large file detected ({file_size_gb:.2f} GB) - Perfect for this tool!")
        
        # Get detailed video info
        with st.spinner("📊 Analyzing video file..."):
            video_info = get_video_info(temp_input_path)
            if video_info:
                col1, col2 = st.columns(2)
                with col1:
                    st.markdown(f"""
                    **Video Details:**
                    - Duration: {video_info['duration']:.1f} seconds
                    - Resolution: {video_info['resolution']}
                    - Codec: {video_info['codec']}
                    """)
                with col2:
                    st.markdown(f"""
                    **File Details:**
                    - Format: {video_info['format']}
                    - Bitrate: {video_info['bitrate']}
                    - Size: {format_file_size(video_info['size'])}
                    """)
        
        # Conversion settings
        st.subheader("⚙️ Conversion Settings")
        col1, col2, col3 = st.columns(3)
        
        with col1:
            quality = st.selectbox(
                "Quality Preset",
                options=['copy', 'ultra_fast', 'fast', 'medium', 'high', 'ultra_high'],
                index=3,
                help="""
                - **Copy**: Just change container (fastest, no re-encoding)
                - **Ultra Fast**: Lowest quality, very fast conversion
                - **Fast**: Lower quality, faster conversion  
                - **Medium**: Balanced quality and speed
                - **High**: Better quality, slower conversion
                - **Ultra High**: Best quality, very slow conversion
                """
            )
        
        with col2:
            target_size_enabled = st.checkbox(
                "Target specific output size",
                help="Enable to compress to a specific file size"
            )
            
            target_size_gb = None
            if target_size_enabled:
                target_size_gb = st.slider(
                    "Target size (GB)",
                    min_value=1.0,
                    max_value=min(36.0, file_size_gb),
                    value=min(5.0, file_size_gb * 0.7),
                    step=0.5
                )
        
        with col3:
            output_filename = st.text_input(
                "Output filename",
                value=file_name.replace('.mkv', '_converted.mp4'),
                help="Name for the converted MP4 file"
            )
        
        # Start conversion
        if st.button("🚀 Start Conversion", type="primary", use_container_width=True):
            if not output_filename.endswith('.mp4'):
                output_filename += '.mp4'
            
            # Determine output path
            if input_method == "Local File Path (36GB+)":
                # Save output in same directory as input
                input_dir = os.path.dirname(temp_input_path)
                output_path = os.path.join(input_dir, output_filename)
            else:
                # Use temp directory for uploaded files
                temp_dir = tempfile.gettempdir()
                output_path = os.path.join(temp_dir, output_filename)
            
            # Progress tracking
            progress_placeholder = st.empty()
            status_placeholder = st.empty()
            
            def progress_update(message):
                progress_placeholder.info(f"⏳ {message}")
            
            # Display conversion info
            st.info(f"🔄 Converting: {file_name} → {output_filename}")
            if target_size_gb:
                st.info(f"🎯 Target size: {target_size_gb} GB")
            
            # Start conversion
            with st.spinner("🔥 Converting video... This may take considerable time for 36GB+ files."):
                success, message = convert_mkv_to_mp4(
                    temp_input_path, 
                    output_path, 
                    quality=quality,
                    target_size_gb=target_size_gb,
                    progress_callback=progress_update
                )
            
            if success:
                status_placeholder.success(f"✅ {message}")
                
                # Show output file info
                if os.path.exists(output_path):
                    output_size_gb = get_file_size_gb(output_path)
                    compression_ratio = file_size_gb / output_size_gb if output_size_gb > 0 else 1
                    
                    st.markdown(f"""
                    <div style="background-color: #d4edda; color: #155724; padding: 1rem; border-radius: 0.5rem; border-left: 4px solid #28a745;">
                    <h4>🎉 Conversion Successful!</h4>
                    <p><strong>Output Size:</strong> {output_size_gb:.2f} GB</p>
                    <p><strong>Compression Ratio:</strong> {compression_ratio:.2f}:1</p>
                    <p><strong>Output Location:</strong> {output_path}</p>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    # Offer download for small files only
                    if input_method == "Upload File (≤200MB)" and output_size_gb < 0.2:
                        with open(output_path, 'rb') as f:
                            converted_data = f.read()
                        
                        st.download_button(
                            label="⬇️ Download Converted MP4",
                            data=converted_data,
                            file_name=output_filename,
                            mime="video/mp4",
                            use_container_width=True
                        )
                    else:
                        st.info(f"📁 Large file converted successfully! Find your MP4 at: `{output_path}`")
            else:
                status_placeholder.error(f"❌ {message}")
            
            # Cleanup uploaded temp files
            if input_method == "Upload File (≤200MB)" and temp_input_path and temp_input_path != file_path:
                try:
                    os.unlink(temp_input_path)
                except:
                    pass
    
    # Additional information
    st.subheader("ℹ️ Information & Tips")
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("""
        **Features:**
        - Supports files up to 36GB+
        - Multiple quality presets
        - Target file size option
        - Local file path input
        - Progress monitoring
        
        **Input Format:** MKV files
        **Output Format:** MP4 (H.264 video, AAC audio)
        """)
    
    with col2:
        st.markdown("""
        **Tips for Large Files (36GB+):**
        - Use 'Copy' if you just need format change
        - 'Fast' mode for quick conversion with decent quality
        - Be patient - 36GB files can take hours to process
        - Ensure sufficient disk space (2x file size recommended)
        - Use target size feature to control output size
        """)

if __name__ == "__main__":
    main()