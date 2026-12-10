function result = battery_cycle_draw(spec, force)
%BATTERY_CYCLE_DRAW Headless 双 Y 轴电池长循环图。
%   输入是 battery_core.make_plot_spec() 的后端无关 JSON spec。
%   输出 300 dpi TIF、可编辑 FIG，并在发布前完成数据/DPI/标注自检。
    if nargin < 2
        force = false;
    end
    outdir = spec.outdir;
    stem = spec.stem;
    tif_path = fullfile(outdir, [stem '.tif']);
    fig_path = fullfile(outdir, [stem '.fig']);
    if ~force
        for k = 1:numel({tif_path, fig_path})
            target = {tif_path, fig_path};
            if exist(target{k}, 'file')
                error('battery:OutputExists', '输出已存在，拒绝覆盖: %s', target{k});
            end
        end
    end

    style = spec.style;
    plot_charge = isfield(style, 'plot_charge') && logical(style.plot_charge);
    page_w = style.page_in(1);
    page_h = style.page_in(2);
    dpi = style.dpi;
    font_name = style.font;
    font_size = style.font_size;
    current_font_size = style.current_font_size;
    line_width = style.line_width;
    axis_width = style.axis_width;
    if isfield(style, 'axes_pos')
        ax_pos = style.axes_pos(:).';
    else
        ax_pos = [0.14, 0.22, 0.707, 0.690];
    end
    ax_w_in = ax_pos(3) * page_w;
    ax_h_in = ax_pos(4) * page_h;

    cycles = spec.cycles;
    n = numel(cycles);
    x = zeros(n, 1);
    q_charge = nan(n, 1);
    q_discharge = nan(n, 1);
    ce = nan(n, 1);
    ce_flagged = false(n, 1);
    for k = 1:n
        x(k) = double(cycles(k).cycle_display);
        if isfield(cycles(k), 'q_charge_specific_mAh_g') && ~isempty(cycles(k).q_charge_specific_mAh_g)
            q_charge(k) = double(cycles(k).q_charge_specific_mAh_g);
        end
        if isfield(cycles(k), 'q_discharge_specific_mAh_g') && ~isempty(cycles(k).q_discharge_specific_mAh_g)
            q_discharge(k) = double(cycles(k).q_discharge_specific_mAh_g);
        end
        if isfield(cycles(k), 'ce_percent') && ~isempty(cycles(k).ce_percent)
            ce(k) = double(cycles(k).ce_percent);
        end
        if isfield(cycles(k), 'ce_flagged') && ~isempty(cycles(k).ce_flagged)
            ce_flagged(k) = logical(cycles(k).ce_flagged);
        end
    end

    labels = cell(numel(spec.current_segments), 1);
    for k = 1:numel(spec.current_segments)
        labels{k} = spec.current_segments(k).label;
    end
    rate_values = {};
    if numel(labels) == 1
        current_text = labels{1};
    else
        rates = sort(unique([spec.current_segments.current_density_A_g]));
        groups = {};
        for k = 1:numel(rates)
            value = rates(k);
            if isempty(groups) || abs(value - groups{end}(end)) / groups{end}(end) > 0.02
                groups{end+1} = value; %#ok<AGROW>
            else
                group = groups{end};
                group(end+1) = value;
                groups{end} = group;
            end
        end
        for k = 1:numel(groups)
            rate_values{end+1} = sprintf('%.3g', median(groups{k})); %#ok<AGROW>
        end
        current_text = [strjoin(rate_values, ' / ') ' A g⁻¹'];
    end
    current_cluster_count = max(1, numel(rate_values));
    annotation_lines = 1;
    if exist('rate_values', 'var') && numel(rate_values) > 6
        lines = {};
        for first = 1:6:numel(rate_values)
            last = min(first+5, numel(rate_values));
            lines{end+1} = strjoin(rate_values(first:last), ' / ');
        end
        current_text = [strjoin(lines, newline) ' A g⁻¹'];
        annotation_lines = numel(lines);
    end

    old_pwd = pwd;
    cd(outdir);
    fig = figure('Visible', 'off', 'Units', 'inches', ...
        'Position', [0 0 page_w page_h], 'Color', 'w', 'Name', stem, ...
        'MenuBar', 'none', 'ToolBar', 'none', 'NumberTitle', 'off', ...
        'HandleVisibility', 'on');
    cleanup_fig = onCleanup(@() close_restore(fig, old_pwd)); %#ok<NASGU>

    ax = axes(fig, 'Units', 'normalized', 'Position', ax_pos, ...
        'Color', 'none', 'FontName', font_name, 'FontSize', font_size, ...
        'LineWidth', axis_width, 'Box', 'off');
    hold(ax, 'on');
    axL = ax;
    axR = ax;

    charge_rgb = hex_rgb(style.charge_color);
    discharge_rgb = hex_rgb(style.discharge_color);
    ce_rgb = hex_rgb(style.ce_color);
    ce_flag_rgb = hex_rgb(style.ce_flag_color);
    yyaxis(ax, 'left');
    if plot_charge
        h_charge = plot(ax, x, q_charge, '-o', 'Color', charge_rgb, ...
            'LineWidth', line_width, 'MarkerSize', 5.5, ...
            'MarkerFaceColor', 'none', 'MarkerEdgeColor', charge_rgb, ...
            'Clipping', 'on', 'Tag', 'charge_capacity');
    else
        h_charge = [];
        q_charge(:) = NaN;
    end
    h_discharge = plot(ax, x, q_discharge, '-o', 'Color', discharge_rgb, ...
        'LineWidth', line_width, 'MarkerSize', 5.5, ...
        'MarkerFaceColor', 'none', 'MarkerEdgeColor', discharge_rgb, ...
        'Clipping', 'on', 'Tag', 'discharge_capacity');
    yyaxis(ax, 'right');
    h_ce = plot(ax, x, ce, '-o', 'Color', ce_rgb, ...
        'LineWidth', line_width, 'MarkerSize', 5.5, ...
        'MarkerFaceColor', 'none', 'MarkerEdgeColor', ce_rgb, ...
        'Clipping', 'on', 'Tag', 'coulombic_efficiency');
    flag_index = find(ce_flagged & isfinite(ce));
    h_ce_flag = [];
    if ~isempty(flag_index)
        h_ce_flag = plot(ax, x(flag_index), ce(flag_index), 'o', ...
            'Color', ce_flag_rgb, 'MarkerFaceColor', ce_flag_rgb, ...
            'MarkerEdgeColor', ce_flag_rgb, 'MarkerSize', 5.5, ...
            'LineStyle', 'none', 'Clipping', 'on', 'Tag', 'ce_above_110');
    end

    ax.XAxis.Limits = style.xlim;
    ax.XAxis.TickValues = style.x_major_ticks;
    ax.XAxis.TickLabels = arrayfun(@(value) sprintf('%d', round(value)), ...
        style.x_major_ticks, 'UniformOutput', false);
    ax.XAxis.Exponent = 0;
    ax.XAxis.ExponentMode = 'manual';
    ax.XAxis.MinorTick = 'off';
    ax.XAxis.MinorTickValues = style.x_minor_ticks;
    ax.YAxis(1).Limits = style.left_ylim;
    ax.YAxis(1).TickValues = style.left_major_ticks;
    ax.YAxis(1).MinorTick = 'off';
    ax.YAxis(1).MinorTickValues = style.left_minor_ticks;
    ax.YAxis(2).Limits = style.right_ylim;
    ax.YAxis(2).TickValues = style.right_major_ticks;
    ax.YAxis(2).MinorTick = 'off';
    ax.YAxis(2).MinorTickValues = style.right_minor_ticks;

    % R2026a 的 ruler TickLength 归一化尺度与旧版不同；按 300 dpi 实测校准到约 30/12 px。
    x_major = 0.0128;
    x_minor = 0.0018;
    y_major = 0.0128;
    y_minor = 0.0018;
    ax.XAxis.TickLength = [x_major x_minor];
    ax.XAxis.TickDirection = 'out';
    ax.XAxis.Color = 'k';
    ax.XAxis.TickLabelColor = 'k';
    ax.XAxis.LineWidth = axis_width;
    for ruler_index = 1:2
        ruler = ax.YAxis(ruler_index);
        ruler.TickLength = [y_major y_minor];
        ruler.TickDirection = 'out';
        if ruler_index == 2
            ruler.Color = ce_rgb;
            ruler.TickLabelColor = ce_rgb;
        else
            ruler.Color = 'k';
            ruler.TickLabelColor = 'k';
        end
        ruler.LineWidth = axis_width;
        ruler.FontName = font_name;
        ruler.FontSize = font_size;
    end
    % Native minor tick 在 R2026a 不区分主/次长度；用 12 px 注释矩形绘制次刻度。
    minor_px = 12;
    tick_thick_px = max(2, round(axis_width / 72 * dpi));
    x_norm = @(v) (v - style.xlim(1)) / diff(style.xlim);
    y_left_norm = @(v) (v - style.left_ylim(1)) / diff(style.left_ylim);
    y_right_norm = @(v) (v - style.right_ylim(1)) / diff(style.right_ylim);
    for tick_index = 1:numel(style.x_minor_ticks)
        tick_value = style.x_minor_ticks(tick_index);
        annotation(fig, 'rectangle', ...
            [ax_pos(1)+ax_pos(3)*x_norm(tick_value), ax_pos(2)-minor_px/(page_h*dpi), ...
             tick_thick_px/(page_w*dpi), minor_px/(page_h*dpi)], ...
            'FaceColor', 'k', 'EdgeColor', 'none', 'Tag', 'minor_tick_x');
    end
    minor_left_handles = {};
    minor_left_values = [];
    for tick_index = 1:numel(style.left_minor_ticks)
        tick_value = style.left_minor_ticks(tick_index);
        handle = annotation(fig, 'rectangle', ...
            [ax_pos(1)-minor_px/(page_w*dpi), ...
             ax_pos(2)+ax_pos(4)*y_left_norm(tick_value)-tick_thick_px/(2*page_h*dpi), ...
             minor_px/(page_w*dpi), tick_thick_px/(page_h*dpi)], ...
            'FaceColor', 'k', 'EdgeColor', 'none', 'Tag', 'minor_tick_y_left');
        minor_left_handles{end+1} = handle; %#ok<AGROW>
        minor_left_values(end+1) = y_left_norm(tick_value); %#ok<AGROW>
    end
    minor_right_handles = {};
    minor_right_values = [];
    for tick_index = 1:numel(style.right_minor_ticks)
        tick_value = style.right_minor_ticks(tick_index);
        handle = annotation(fig, 'rectangle', ...
            [ax_pos(1)+ax_pos(3), ...
             ax_pos(2)+ax_pos(4)*y_right_norm(tick_value)-tick_thick_px/(2*page_h*dpi), ...
             minor_px/(page_w*dpi), tick_thick_px/(page_h*dpi)], ...
            'FaceColor', ce_rgb, 'EdgeColor', 'none', 'Tag', 'minor_tick_y_right');
        minor_right_handles{end+1} = handle; %#ok<AGROW>
        minor_right_values(end+1) = y_right_norm(tick_value); %#ok<AGROW>
    end
    yyaxis(ax, 'left');
    ylabel(ax, 'Specific capacity (mAh g^{-1})', ...
        'FontName', font_name, 'FontSize', font_size, ...
        'Color', 'k', 'Interpreter', 'tex');
    yyaxis(ax, 'right');
    ylabel(ax, 'Coulombic efficiency (%)', ...
        'FontName', font_name, 'FontSize', font_size, ...
        'Color', ce_rgb, 'Interpreter', 'none');
    xlabel(ax, 'Cycle number', 'FontName', font_name, ...
        'FontSize', font_size, 'Color', 'k', 'Interpreter', 'none');
    ax.XAxis.TickLabelRotation = 0;
    ax.XAxis.TickLabelRotationMode = 'manual';
    ax.XLabel.Visible = 'on';
    ax.XAxis.LimitsMode = 'manual';
    ax.XAxis.TickValuesMode = 'manual';
    ax.XAxis.MinorTickValuesMode = 'manual';
    for ruler_index = 1:2
        ruler = ax.YAxis(ruler_index);
        ruler.LimitsMode = 'manual';
        ruler.TickValuesMode = 'manual';
        ruler.MinorTickValuesMode = 'manual';
    end
    grid(ax, 'off');
    ax.Layer = 'top';

    frame = annotation(fig, 'rectangle', ax_pos, ...
        'EdgeColor', 'k', 'FaceColor', 'none', 'LineWidth', axis_width);
    frame.Tag = 'frame_box';
    spine_w = (axis_width / 72) / page_w;
    right_spine = annotation(fig, 'rectangle', ...
        [ax_pos(1)+ax_pos(3)-spine_w/2, ax_pos(2), spine_w, ax_pos(4)], ...
        'EdgeColor', ce_rgb, 'FaceColor', 'none', 'LineWidth', axis_width);
    right_spine.Tag = 'right_spine';

    txt = [];
    placement = '';
    annotation_degraded = false;
    annotation_summarized = false;
    annotation_outside_top = false;
    annotation_fallback = false;
    figure_px = [page_w page_h] * dpi;
    axes_aspect_ratio = ax_pos(3)*page_w / (ax_pos(4)*page_h);
    drawnow;
    old_axes_units = axL.Units;
    axL.Units = 'pixels';
    axes_size_px = axL.Position(3:4);
    axL.Units = old_axes_units;
    [txt, placement] = place_annotation_inside(axL, current_text, ...
        font_name, current_font_size, axes_size_px, x, q_charge, q_discharge, ce, axR);
    if isempty(txt) && annotation_lines > 1
        top_text = [strjoin(rate_values, ', ') ' A g⁻¹'];
        [txt, top_box] = top_current_density(fig, axL, top_text, ...
            font_name, current_font_size, figure_px);
        if ~isempty(txt)
            ax_pos(4) = ax_pos(4) - 60/(page_h*dpi);
            ax.Position = ax_pos;
            frame.Position = ax_pos;
            right_spine.Position = [ax_pos(1)+ax_pos(3)-spine_w/2, ...
                ax_pos(2), spine_w, ax_pos(4)];
            for k = 1:numel(minor_left_handles)
                minor_left_handles{k}.Position = ...
                    [ax_pos(1)-minor_px/(page_w*dpi), ...
                     ax_pos(2)+ax_pos(4)*minor_left_values(k)-tick_thick_px/(2*page_h*dpi), ...
                     minor_px/(page_w*dpi), tick_thick_px/(page_h*dpi)];
            end
            for k = 1:numel(minor_right_handles)
                minor_right_handles{k}.Position = ...
                    [ax_pos(1)+ax_pos(3), ...
                     ax_pos(2)+ax_pos(4)*minor_right_values(k)-tick_thick_px/(2*page_h*dpi), ...
                     minor_px/(page_w*dpi), tick_thick_px/(page_h*dpi)];
            end
            axL.Units = 'pixels';
            axes_size_px = axL.Position(3:4);
            axL.Units = old_axes_units;
            axes_aspect_ratio = ax_pos(3)*page_w / (ax_pos(4)*page_h);
            annotation_fallback = true;
            current_text = top_text;
            annotation_lines = 1;
            annotation_outside_top = true;
            placement = 'outside_top';
            fprintf('AXES_TOP_SHIFT_PX=60\n');
            fprintf('TOP_ANNOTATION_BOX=%.1f,%.1f,%.1f,%.1f\n', top_box);
            fprintf('ANNOTATION_WARNING=坐标区内放不下完整倍率列表，已下移坐标区并移到顶部页边\n');
        end
    end
    if isempty(txt) && annotation_lines > 1
        rates = cellfun(@(value) sscanf(value, '%f'), rate_values);
        current_text = sprintf('%g–%g A g⁻¹（%d 组）', ...
            min(rates), max(rates), current_cluster_count);
        [txt, placement] = place_annotation_inside(axL, current_text, ...
            font_name, current_font_size, axes_size_px, x, q_charge, q_discharge, ce, axR);
        if ~isempty(txt)
            annotation_lines = 1;
            annotation_summarized = true;
            fprintf('ANNOTATION_WARNING=倍率段数过多，图上改为电流密度范围；完整分段保留在审计\n');
        end
    end
    if isempty(txt)
        [txt, outside_box] = outside_current_density(fig, ax, current_text, ...
            font_name, current_font_size, figure_px, ax_pos, dpi);
        placement = 'outside_bottom_left';
        annotation_degraded = true;
        fprintf('OUTSIDE_ANNOTATION_BOX=%.1f,%.1f,%.1f,%.1f\n', outside_box);
        fprintf('ANNOTATION_WARNING=坐标区内无安全位置，电流密度标注已显式移到 xlabel 下方\n');
    end
    font_handles = {ax.XAxis, ax.YAxis(1), ax.YAxis(2), ax.XLabel, ...
        ax.YAxis(1).Label, ax.YAxis(2).Label, txt};
    font_sizes = zeros(numel(font_handles), 1);
    for k = 1:numel(font_handles)
        font_sizes(k) = font_handles{k}.FontSize;
    end
    if any(abs(font_sizes - font_size) > 1e-9)
        error('battery:FontSize', 'FIG 文本字号不统一: %s', mat2str(font_sizes));
    end
    fig.UserData.annotation_degraded = annotation_degraded;
    fprintf('ANNOTATION_LINE_COUNT=%d\n', annotation_lines);
    fprintf('ANNOTATION_SUMMARIZED=%d\n', annotation_summarized);
    fprintf('ANNOTATION_OUTSIDE_TOP=%d\n', annotation_outside_top);
    fprintf('ANNOTATION_FALLBACK=%d\n', annotation_fallback);
    fprintf('AXES_ASPECT_RATIO=%.6f\n', axes_aspect_ratio);
    fprintf('AXES_POS_RENDERED=%.6f,%.6f,%.6f,%.6f\n', ax_pos);
    fprintf('AXES_TOP_Y_PX=%d\n', round((1-(ax_pos(2)+ax_pos(4)))*figure_px(2)));
    fprintf('ANNOTATION_DEGRADED=%d\n', annotation_degraded);

    if (~plot_charge && ~isempty(h_charge)) || ...
            (plot_charge && numel(h_charge.XData) ~= n) || ...
            numel(h_discharge.XData) ~= n || numel(h_ce.XData) ~= n
        error('battery:PointCount', '曲线点数与 canonical 表不一致');
    end
    if ~isempty(findall(fig, 'Type', 'legend'))
        error('battery:UnexpectedLegend', '用户要求无图例，但 FIG 中存在 legend');
    end
    if (plot_charge && abs(h_charge.LineWidth - line_width) > 1e-9) || ...
            abs(h_discharge.LineWidth - line_width) > 1e-9 || ...
            abs(h_ce.LineWidth - line_width) > 1e-9
        error('battery:LineWidth', '曲线线宽不符合 2 pt 约定');
    end
    flag_point_count = numel(flag_index);
    if ~isempty(h_ce_flag) && numel(h_ce_flag.XData) ~= flag_point_count
        error('battery:CEFlagPointCount', 'CE>110 标记点数与审计不一致');
    end
    fprintf('CE_FLAGGED_POINTS=%d\n', flag_point_count);

    fig.PaperUnits = 'inches';
    fig.PaperPosition = [0 0 page_w page_h];
    fig.PaperSize = [page_w page_h];
    [~, temp_base] = fileparts(tempname);
    temp_tif = ['.' temp_base '.tif'];
    temp_fig = ['.' temp_base '.fig'];
    cleanup_temp = onCleanup(@() delete_temp({temp_tif, temp_fig})); %#ok<NASGU>

    excluded_positions = [];
    annotation_pixel_attempts = 0;
    while true
        if exist(temp_tif, 'file')
            delete(temp_tif);
        end
        exportgraphics(fig, temp_tif, 'ContentType', 'image', ...
            'Resolution', dpi, 'BackgroundColor', 'white', 'Padding', 'figure');
        pad_to_page(temp_tif, page_w, page_h, dpi);
        [annotation_box_px, annotation_color_pixels, annotation_expanded_box_px, ...
         annotation_min_color_distance_px, annotation_top_spine_gap_px, ...
         annotation_top_margin_px, annotation_bottom_margin_px] = ...
            annotation_pixel_metrics(temp_tif, txt, fig, figure_px, ax_pos);
        annotation_pixel_attempts = annotation_pixel_attempts + 1;
        fprintf('ANNOTATION_COLOR_PIXELS=%d\n', annotation_color_pixels);
        fprintf('ANNOTATION_BOX_PX=%d,%d,%d,%d\n', annotation_box_px);
        fprintf('ANNOTATION_EXPANDED_BOX_PX=%d,%d,%d,%d\n', annotation_expanded_box_px);
        fprintf('ANNOTATION_MIN_COLOR_DISTANCE_PX=%d\n', annotation_min_color_distance_px);
        fprintf('ANNOTATION_TOP_SPINE_GAP_PX=%d\n', annotation_top_spine_gap_px);
        fprintf('ANNOTATION_TOP_MARGIN_PX=%d\n', annotation_top_margin_px);
        fprintf('ANNOTATION_BOTTOM_MARGIN_PX=%d\n', annotation_bottom_margin_px);
        if annotation_color_pixels <= 50 && ...
                annotation_min_color_distance_px >= 20 && ...
                annotation_top_spine_gap_px >= 20 && ...
                annotation_top_margin_px >= 40
            break;
        end
        if annotation_pixel_attempts >= 12
            error('battery:AnnotationPixelCollision', ...
                '标注连续 12 个候选位置均未通过像素碰撞或最小间距检查');
        end
        if any(strcmp(placement, {'outside_bottom_left', 'outside_top'}))
            error('battery:AnnotationPixelCollision', ...
                '坐标区外标注仍未通过像素碰撞或最小间距检查，拒绝发布');
        end
        parts = sscanf(placement, '%f,%f');
        excluded_positions(end+1,:) = parts(:).'; %#ok<AGROW>
        delete(txt);
        txt = [];
        [txt, placement] = place_annotation_inside(axL, current_text, ...
            font_name, current_font_size, axes_size_px, x, q_charge, q_discharge, ce, axR, ...
            excluded_positions);
        if isempty(txt) && annotation_lines > 1 && ~annotation_summarized
            rates = cellfun(@(value) sscanf(value, '%f'), rate_values);
            current_text = sprintf('%g–%g A g⁻¹（%d 组）', ...
                min(rates), max(rates), current_cluster_count);
            [txt, placement] = place_annotation_inside(axL, current_text, ...
                font_name, current_font_size, axes_size_px, x, q_charge, q_discharge, ce, axR, ...
                excluded_positions);
            if ~isempty(txt)
                annotation_lines = 1;
                annotation_summarized = true;
                fprintf('ANNOTATION_WARNING=倍率聚类后仍无安全位置，图上改为范围与组数摘要\n');
            end
        end
        if isempty(txt)
            [txt, outside_box] = outside_current_density(fig, ax, current_text, ...
                font_name, current_font_size, figure_px, ax_pos, dpi);
            placement = 'outside_bottom_left';
            annotation_degraded = true;
            fprintf('OUTSIDE_ANNOTATION_BOX=%.1f,%.1f,%.1f,%.1f\n', outside_box);
            fprintf('ANNOTATION_WARNING=坐标区内无安全位置，电流密度标注已显式移到 xlabel 下方\n');
        end
    end
    info = imfinfo(temp_tif);
    dpi_x = double(info(1).XResolution);
    dpi_y = double(info(1).YResolution);
    if any(~isfinite([dpi_x dpi_y])) || abs(dpi_x - dpi) > 0.1 || abs(dpi_y - dpi) > 0.1
        error('battery:BadDpi', 'TIF 分辨率不是 300 dpi: %g x %g', dpi_x, dpi_y);
    end
    expected_size = round([page_w page_h] * dpi);
    if info(1).Width ~= expected_size(1) || info(1).Height ~= expected_size(2)
        error('battery:BadCanvas', 'TIF 尺寸 %dx%d，预期 %dx%d', ...
            info(1).Width, info(1).Height, expected_size(1), expected_size(2));
    end
    if abs(ax.XAxis.TickLabelRotation) > 1e-9 || ...
            ~strcmp(ax.XAxis.TickLabelRotationMode, 'manual')
        error('battery:XTickRotation', 'X 刻度标签必须水平且模式为 manual');
    end
    if ax.XAxis.Exponent ~= 0 || ~strcmp(ax.XAxis.ExponentMode, 'manual')
        error('battery:XTickExponent', 'X 轴不得使用指数记法');
    end
    x_tick_labels = ax.XAxis.TickLabels;
    x_tick_numbers = str2double(x_tick_labels);
    if any(~isfinite(x_tick_numbers)) || ...
            any(abs(x_tick_numbers - style.x_major_ticks(:)) > 1e-9) || ...
            any(abs(x_tick_numbers - round(x_tick_numbers)) > 1e-9)
        error('battery:XTickLabelText', 'X 刻度标签必须是整数圈号');
    end
    fprintf('X_TICK_LABELS=%s\n', strjoin(x_tick_labels, '|'));
    fprintf('X_TICK_EXPONENT=%d\n', ax.XAxis.Exponent);
    [x_tick_min_gap, x_tick_label_height, tick_rows] = ...
        check_xtick_label_gaps(temp_tif, ax_pos, style);
    fprintf('X_TICK_STEP=%g\n', diff(style.x_major_ticks(1:2)));
    fprintf('X_TICK_MIN_GAP=%d\n', x_tick_min_gap);
    fprintf('X_TICK_LABEL_HEIGHT=%d\n', x_tick_label_height);
    xlabel_band = check_bottom_text_bands(temp_tif, ax_pos, tick_rows);
    fprintf('XLABEL_BAND_ROWS=%d-%d\n', xlabel_band.rows);
    fprintf('XLABEL_BAND_WIDTH=%d\n', xlabel_band.width);
    fprintf('XLABEL_BAND_HEIGHT=%d\n', xlabel_band.height);
    fprintf('XLABEL_INK_PIXELS=%d\n', xlabel_band.ink);
    fprintf('BOTTOM_BAND_WIDTH=%d\n', xlabel_band.width);
    fprintf('BOTTOM_BAND_INK=%d\n', xlabel_band.ink);
    fprintf('XLABEL_TEXT_BLOCK_COUNT=%d\n', xlabel_band.text_block_count);
    [left_title, right_title, rightmost_ink] = check_ytitle_ink(temp_tif, ax_pos, style);
    fprintf('Y_TITLE_LEFT_BOUNDS=%d,%d,%d,%d\n', left_title);
    fprintf('Y_TITLE_RIGHT_BOUNDS=%d,%d,%d,%d\n', right_title);
    fprintf('Y_TITLE_RIGHTMOST_INK_COL=%d\n', rightmost_ink);

    savefig(fig, temp_fig);
    edit_fig = openfig(temp_fig, 'invisible');
    cleanup_edit = onCleanup(@() close_if_handle(edit_fig)); %#ok<NASGU>
    edit_lines = findall(edit_fig, 'Type', 'line');
    tagged = false(size(edit_lines));
    for k = 1:numel(edit_lines)
        tag = get(edit_lines(k), 'Tag');
        tagged(k) = any(strcmp(tag, {'charge_capacity', 'discharge_capacity', 'coulombic_efficiency'}));
    end
    expected_lines = 2 + double(plot_charge);
    if nnz(tagged) ~= expected_lines
        error('battery:BadFig', '可编辑 FIG 目标曲线数量不符');
    end
    if ~isempty(findall(edit_fig, 'Type', 'legend'))
        error('battery:BadFig', '可编辑 FIG 含图例');
    end
    edit_fig.Visible = 'on';
    savefig(edit_fig, temp_fig);

    if force
        movefile(temp_tif, tif_path, 'f');
        movefile(temp_fig, fig_path, 'f');
    else
        movefile(temp_tif, tif_path);
        movefile(temp_fig, fig_path);
    end
    fprintf('页面: %.3f x %.3f in\n', page_w, page_h);
    fprintf('TIF: %s (%d x %d px, %g x %g dpi)\n', tif_path, ...
        info(1).Width, info(1).Height, dpi_x, dpi_y);
    fprintf('FIG: %s\n', fig_path);
    charge_points = 0;
    if plot_charge
        charge_points = numel(h_charge.XData);
    end
    fprintf('CURRENT_CLUSTER_COUNT=%d\n', current_cluster_count);
    fprintf('CURRENT_CLUSTER_VALUES=%s\n', strjoin(rate_values, ' / '));
    fprintf('ANNOTATION_PIXEL_ATTEMPTS=%d\n', annotation_pixel_attempts);
    fprintf('ANNOTATION_POSITION=%s\n', placement);
    fprintf('自检: discharge=%d ce=%d charge=%d, 无图例, 标注位置 %s\n', ...
        numel(h_discharge.XData), numel(h_ce.XData), charge_points, placement);
    result = struct('tif', tif_path, 'fig', fig_path, ...
        'point_count', n, 'annotation_position', placement, ...
        'annotation_degraded', annotation_degraded, ...
        'dpi', [dpi_x dpi_y], 'size_px', [info(1).Width info(1).Height]);
end

function [box_px, color_count, expanded_box_px, min_color_distance_px, ...
        top_spine_gap_px, top_margin_px, bottom_margin_px] = ...
        annotation_pixel_metrics(path, txt, fig, figure_px, ax_pos)
%ANNOTATION_PIXEL_METRICS 在导出 TIF 上量膨胀框彩色像素与最小间距。
    image = double(imread(path));
    if size(image, 3) == 1
        image = repmat(image, [1 1 3]);
    end
    [h, w] = size(image, 1:2);
    fig.Units = 'pixels';
    fig_position = fig.Position;
    if strcmp(txt.Type, 'text')
        ax = txt.Parent;
        ax.Units = 'pixels';
        ax_position = ax.Position;
        extent = txt.Extent;
        figure_box = [ax_position(1)+extent(1), ax_position(2)+extent(2), ...
                      extent(3), extent(4)];
        x0 = round(figure_box(1) / fig_position(3) * figure_px(1));
        x1 = round((figure_box(1)+figure_box(3)) / fig_position(3) * figure_px(1));
        y0 = round(figure_px(2) - ...
            (figure_box(2)+figure_box(4)) / fig_position(4) * figure_px(2));
        y1 = round(figure_px(2) - figure_box(2) / fig_position(4) * figure_px(2));
    elseif isfield(txt.UserData, 'text_box_norm')
        box_norm = txt.UserData.text_box_norm;
        x0 = round(box_norm(1) * figure_px(1));
        x1 = round((box_norm(1)+box_norm(3)) * figure_px(1));
        y0 = round(figure_px(2) - (box_norm(2)+box_norm(4)) * figure_px(2));
        y1 = round(figure_px(2) - box_norm(2) * figure_px(2));
    else
        txt.Units = 'pixels';
        extent = txt.Position;
        figure_box = [extent(1:2), extent(3:4)];
        x0 = round(figure_box(1) / fig_position(3) * figure_px(1));
        x1 = round((figure_box(1)+figure_box(3)) / fig_position(3) * figure_px(1));
        y0 = round(figure_px(2) - ...
            (figure_box(2)+figure_box(4)) / fig_position(4) * figure_px(2));
        y1 = round(figure_px(2) - figure_box(2) / fig_position(4) * figure_px(2));
    end
    x0 = max(1, min(w, x0));
    x1 = max(1, min(w, x1));
    y0 = max(1, min(h, y0));
    y1 = max(1, min(h, y1));
    if x1 < x0 || y1 < y0
        error('battery:AnnotationBox', '标注包围盒转换失败');
    end
    box_px = [x0 y0 x1 y1];
    expand_px = 6;
    expanded_box_px = [max(1,x0-expand_px), max(1,y0-expand_px), ...
                       min(w,x1+expand_px), min(h,y1+expand_px)];
    red = image(:,:,1);
    green = image(:,:,2);
    blue = image(:,:,3);
    colored = (red > green+50 & red > blue+50) | ...
              (blue > red+50 & blue > green+50);
    ex0 = expanded_box_px(1);
    ey0 = expanded_box_px(2);
    ex1 = expanded_box_px(3);
    ey1 = expanded_box_px(4);
    color_count = nnz(colored(ey0:ey1, ex0:ex1));
    [color_y, color_x] = find(colored);
    if isempty(color_x)
        min_color_distance_px = intmax('int32');
    else
        dx = max(max((x0-1)-color_x, 0), color_x-(x1-1));
        dy = max(max((y0-1)-color_y, 0), color_y-(y1-1));
        min_color_distance_px = round(sqrt(min(dx.^2 + dy.^2)));
    end
    axis_top_y = round((1 - (ax_pos(2)+ax_pos(4))) * h);
    if y1 < axis_top_y
        top_spine_gap_px = axis_top_y - y1;
    elseif y0 > axis_top_y
        top_spine_gap_px = y0 - axis_top_y;
    else
        top_spine_gap_px = 0;
    end
    top_margin_px = y0 - 1;
    bottom_margin_px = h - y1;
    if color_count > 0
        color_rows = find(any(colored(ey0:ey1, ex0:ex1), 2));
        color_cols = find(any(colored(ey0:ey1, ex0:ex1), 1));
        fprintf('ANNOTATION_COLOR_BOUNDS=%d,%d,%d,%d\n', ...
            ex0+color_cols(1)-1, ey0+color_rows(1)-1, ...
            ex0+color_cols(end)-1, ey0+color_rows(end)-1);
    end
end

function [points, ax_position] = annotation_points(x, q_charge, q_discharge, ce, axL, axR)
%ANNOTATION_POINTS 把三组数据点映射到绘图区像素坐标。
    old_units = axL.Units;
    axL.Units = 'pixels';
    ax_position = axL.Position;
    axL.Units = old_units;
    xlim_l = axL.XAxis.Limits;
    ylim_l = axL.YAxis(1).Limits;
    ylim_r = axR.YAxis(2).Limits;
    points = [];
    for values = {q_charge, q_discharge}
        values = values{1};
        xn = (x - xlim_l(1)) / diff(xlim_l) * ax_position(3);
        yn = (values - ylim_l(1)) / diff(ylim_l) * ax_position(4);
        points = [points; [xn yn]]; %#ok<AGROW>
    end
    xn = (x - xlim_l(1)) / diff(xlim_l) * ax_position(3);
    yn = (ce - ylim_r(1)) / diff(ylim_r) * ax_position(4);
    points = [points; [xn yn]]; %#ok<AGROW>
    points = points(all(isfinite(points), 2), :);
end

function ok = annotation_box_clear(box, points, ax_position)
%ANNOTATION_BOX_CLEAR 检查文字框是否越界或压住任意数据点。
    if box(1) < 0 || box(2) < 0 || ...
            box(3) > ax_position(3) || box(4) > ax_position(4)
        ok = false;
        return;
    end
    pad = 0.008 * min(ax_position(3:4));
    inside = points(:,1) >= box(1)-pad & points(:,1) <= box(3)+pad & ...
             points(:,2) >= box(2)-pad & points(:,2) <= box(4)+pad;
    ok = ~any(inside);
end

function [txt, placement] = place_annotation_inside(axL, current_text, ...
        font_name, font_size, axes_size_px, x, q_charge, q_discharge, ce, axR, excluded)
%PLACE_ANNOTATION_INSIDE 按实际文字尺寸从坐标区左下开始寻找无数据点位置。
    if nargin < 11
        excluded = [];
    end
    txt = text(axL, 0, 0, current_text, ...
        'Units', 'pixels', 'FontName', font_name, ...
        'FontSize', font_size, 'Color', 'k', ...
        'HorizontalAlignment', 'left', 'VerticalAlignment', 'bottom', ...
        'Interpreter', 'none', 'Margin', 0.002, 'Tag', 'current_density');
    drawnow;
    text_size_px = txt.Extent(3:4);
    text_size_norm = text_size_px ./ axes_size_px;
    max_x = 0.960 - text_size_norm(1);
    fprintf('ANNOTATION_SIZE_NORM=%.3f,%.3f MAX_X=%.3f\n', ...
        text_size_norm, max_x);
    placement = '';
    [points, ax_position] = annotation_points(x, q_charge, q_discharge, ce, axL, axR);
    if max_x >= 0.018
        x_candidates = unique([0.018, max_x, (0.018+max_x)/2]);
        y_candidates = 0.035:0.08:(0.982-text_size_norm(2));
        for y_candidate = y_candidates
            for x_candidate = x_candidates
                if candidate_excluded(x_candidate, y_candidate, excluded)
                    continue;
                end
                position_px = [x_candidate*axes_size_px(1), y_candidate*axes_size_px(2)];
                box = [position_px, position_px+text_size_px];
                if annotation_box_clear(box, points, ax_position)
                    txt.Position = position_px;
                    drawnow;
                    placement = sprintf('%.3f,%.3f', x_candidate, y_candidate);
                    return;
                end
            end
        end
        for y_candidate = 0.035:0.02:(0.982-text_size_norm(2))
            for x_candidate = 0.018:0.02:max_x
                if candidate_excluded(x_candidate, y_candidate, excluded)
                    continue;
                end
                position_px = [x_candidate*axes_size_px(1), y_candidate*axes_size_px(2)];
                box = [position_px, position_px+text_size_px];
                if annotation_box_clear(box, points, ax_position)
                    txt.Position = position_px;
                    drawnow;
                    placement = sprintf('%.3f,%.3f', x_candidate, y_candidate);
                    return;
                end
            end
        end
    end
    delete(txt);
    txt = [];
end

function excluded_flag = candidate_excluded(x_candidate, y_candidate, excluded)
%CANDIDATE_EXCLUDED 跳过已因像素碰撞被拒绝的候选位置。
    excluded_flag = false;
    for k = 1:size(excluded, 1)
        if abs(x_candidate - excluded(k,1)) < 0.002 && ...
                abs(y_candidate - excluded(k,2)) < 0.002
            excluded_flag = true;
            return;
        end
    end
end

function [txt, box_px] = top_current_density(fig, axL, current_text, ...
        font_name, font_size, figure_px)
%TOP_CURRENT_DENSITY 坐标区内放不下时，使用顶部页边展示完整倍率列表。
    box_px = [0.08*figure_px(1), 0.920*figure_px(2), ...
              0.84*figure_px(1), 0.074*figure_px(2)];
    old_units = axL.Units;
    axL.Units = 'normalized';
    ax_pos = axL.Position;
    axL.Units = 'pixels';
    axes_size_px = axL.Position(3:4);
    axL.Units = old_units;
    measure_txt = text(axL, 1, 1, current_text, ...
        'Units', 'pixels', 'FontName', font_name, 'FontSize', font_size, ...
        'Interpreter', 'none', 'Margin', 0.001);
    drawnow;
    extent = measure_txt.Extent;
    delete(measure_txt);
    text_width_norm = extent(3) / axes_size_px(1) * ax_pos(3);
    text_height_norm = extent(4) / axes_size_px(2) * ax_pos(4);
    fprintf('TOP_TEXT_SIZE_NORM=%.3f,%.3f\n', ...
        text_width_norm, text_height_norm);
    if text_width_norm > 0.84 || text_height_norm > 0.074
        txt = [];
        box_px = [];
        return;
    end
    top_margin_px = 41;
    text_top_norm = 1 - top_margin_px/figure_px(2);
    text_bottom_norm = text_top_norm - text_height_norm;
    box_px = [0.08*figure_px(1), text_bottom_norm*figure_px(2), ...
              0.84*figure_px(1), text_height_norm*figure_px(2)];
    txt = annotation(fig, 'textbox', ...
        [0.08, text_bottom_norm, 0.84, text_height_norm], ...
        'String', current_text, 'FontName', font_name, ...
        'FontSize', font_size, 'Color', 'k', ...
        'BackgroundColor', 'none', 'EdgeColor', 'none', ...
        'HorizontalAlignment', 'center', 'VerticalAlignment', 'middle', ...
        'Interpreter', 'none', 'FitBoxToText', 'off', ...
        'Tag', 'current_density_top');
    txt.UserData.text_box_norm = [0.50-text_width_norm/2, ...
        text_bottom_norm, text_width_norm, text_height_norm];
end

function [txt, box_px] = outside_current_density(fig, ax, current_text, ...
        font_name, font_size, figure_px, ax_pos, dpi)
%OUTSIDE_CURRENT_DENSITY 最后手段：放在 xlabel 下方，并强制 20/40 px 间距。
    ax.Units = 'normalized';
    ax.XLabel.Units = 'normalized';
    xlabel_extent = ax.XLabel.Extent;
    drawnow;
    xlabel_bottom_px = (ax_pos(2) + xlabel_extent(2) * ax_pos(4)) * figure_px(2);
    required_height_px = 1.35 * font_size / 72 * dpi;
    bottom_margin_px = 40;
    gap_px = 20;
    available_height_px = xlabel_bottom_px - gap_px - bottom_margin_px;
    if available_height_px < required_height_px
        error('battery:AnnotationNoSpace', ...
            '坐标区内无安全标注位置，且 xlabel 下方空间不足（可用 %.1f px，需要 %.1f px）', ...
            available_height_px, required_height_px);
    end
    box_px = [0.14 * figure_px(1), bottom_margin_px, ...
              0.70 * figure_px(1), available_height_px];
    txt = annotation(fig, 'textbox', ...
        [box_px(1)/figure_px(1), box_px(2)/figure_px(2), ...
         box_px(3)/figure_px(1), box_px(4)/figure_px(2)], ...
        'String', current_text, 'FontName', font_name, ...
        'FontSize', font_size, 'Color', 'k', ...
        'BackgroundColor', 'w', 'EdgeColor', 'none', ...
        'HorizontalAlignment', 'left', 'VerticalAlignment', 'bottom', ...
        'Interpreter', 'none', 'FitBoxToText', 'off', ...
        'Tag', 'current_density_degraded');
end

function [min_gap, label_height, band_rows] = check_xtick_label_gaps(path, ax_pos, style)
%CHECK_XTICK_LABEL_GAPS 从 TIF 墨迹包围盒检查相邻 X 主刻度标签间隙与字高。
    image = imread(path);
    if size(image, 3) == 1
        image = repmat(image, [1 1 3]);
    end
    gray = rgb2gray(image);
    [h, w] = size(gray);
    left = round(ax_pos(1) * w);
    right = round((ax_pos(1) + ax_pos(3)) * w);
    axis_bottom = round((1 - ax_pos(2)) * h);
    % 先跳过 31 px 主刻度及其抗锯齿过渡，再剔除跨绘图区的图框/脊线行。
    row0 = min(h, axis_bottom + 36);
    row1 = max(row0, floor(0.88 * h) - 5);
    plot_ink_ratio = mean(gray(:, left:right) < 200, 2);
    candidate_rows = row0:row1;
    candidate_rows = candidate_rows( ...
        plot_ink_ratio(candidate_rows) <= 0.50 & ...
        plot_ink_ratio(candidate_rows) >= 0.002);
    if isempty(candidate_rows)
        error('battery:MissingXTickLabel', 'X 刻度标签测量带内没有有效墨迹行');
    end
    row0 = candidate_rows(1);
    row1 = candidate_rows(end);
    band_rows = [row0 row1];
    fprintf('X_TICK_MEASURE_ROWS=%d-%d\n', row0, row1);
    ticks = style.x_major_ticks(:);
    centers = left + (ticks - style.xlim(1)) / diff(style.xlim) * (right - left);
    spacing = median(diff(centers));
    boxes = zeros(numel(ticks), 2);
    heights = zeros(numel(ticks), 1);
    for k = 1:numel(ticks)
        half = spacing / 2 - 2;
        c0 = max(1, round(centers(k) - half));
        c1 = min(w, round(centers(k) + half));
        mask = gray(row0:row1, c0:c1) < 200;
        cols = find(any(mask, 1));
        rows = find(any(mask, 2));
        if isempty(cols) || isempty(rows)
            error('battery:MissingXTickLabel', '第 %d 个 X 刻度标签未检到墨迹', k);
        end
        boxes(k, :) = [c0 + cols(1) - 1, c0 + cols(end) - 1];
        heights(k) = rows(end) - rows(1) + 1;
    end
    gaps = boxes(2:end, 1) - boxes(1:end-1, 2) - 1;
    min_gap = min(gaps);
    label_height = median(heights);
    if min_gap < 8
        error('battery:XTickLabelOverlap', '相邻 X 刻度标签最小间隙 %d px < 8 px', min_gap);
    end
    if label_height < 55 || label_height > 80
        error('battery:FontSizeInk', 'X 刻度数字墨迹高度 %d px 不符合 22 pt 量级', label_height);
    end
end

function band = check_bottom_text_bands(path, ax_pos, tick_rows)
%CHECK_BOTTOM_TEXT_BANDS 校验整条底部带只含一个 xlabel 文本块。
    image = imread(path);
    if size(image, 3) == 1
        image = repmat(image, [1 1 3]);
    end
    gray = rgb2gray(image);
    ink = gray < 200;
    [h, w] = size(ink);
    left = round(ax_pos(1) * w);
    right = round((ax_pos(1) + ax_pos(3)) * w);
    row_start = tick_rows(2) + 1;
    row_counts = sum(ink(row_start:h, :), 2);
    candidate = find(row_counts >= 5);
    if isempty(candidate)
        error('battery:MissingXLabel', 'X 刻度带之下没有文本墨迹');
    end
    runs = split_runs(candidate) + row_start - 1;
    expected_center = (left + right) / 2;
    bands = [];
    matches = [];
    for k = 1:size(runs, 1)
        rows = runs(k,1):runs(k,2);
        if numel(rows) < 10
            continue;
        end
        cols = find(any(ink(rows, :), 1));
        if isempty(cols)
            continue;
        end
        blocks = split_column_blocks(cols, 40);
        valid_blocks = {};
        for b = 1:size(blocks, 1)
            block_cols = blocks(b,1):blocks(b,2);
            if nnz(ink(rows, block_cols)) >= 20
                valid_blocks{end+1} = block_cols; %#ok<AGROW>
            end
        end
        run_added = false;
        for b = 1:numel(valid_blocks)
            block_cols = valid_blocks{b};
            width = block_cols(end) - block_cols(1) + 1;
            height = numel(rows);
            center = (block_cols(1) + block_cols(end)) / 2;
            if width >= 500 && width <= 650 && height >= 60 && height <= 100 && ...
                    abs(center - expected_center) <= 0.02 * w
                if numel(valid_blocks) ~= 1
                    error('battery:BottomBandExtraText', ...
                        'xlabel 所在底部带出现第二个文本块；整带跨度 %d px', ...
                        cols(end)-cols(1)+1);
                end
                bands(end+1,:) = [rows(1) rows(end) cols(1) cols(end)]; %#ok<AGROW>
                matches(end+1) = size(bands, 1); %#ok<AGROW>
                run_added = true;
            end
        end
        if ~run_added && nnz(ink(rows, cols)) >= 20
            bands(end+1,:) = [rows(1) rows(end) cols(1) cols(end)]; %#ok<AGROW>
        end
    end
    if numel(matches) ~= 1
        for k = 1:size(bands, 1)
            fprintf('BOTTOM_TEXT_BAND=%d,%d,%d,%d\n', bands(k,:));
        end
        error('battery:MissingXLabel', ...
            '未找到唯一独立的 Cycle number 文本带；候选数=%d', numel(matches));
    end
    index = matches(1);
    for k = 1:size(bands, 1)
        if k == index
            continue;
        end
        overlap = bands(k,1) <= bands(index,2) && bands(k,2) >= bands(index,1);
        gap = max(bands(k,1) - bands(index,2) - 1, ...
                  bands(index,1) - bands(k,2) - 1);
        if overlap || gap < 20
            error('battery:XLabelBandOverlap', ...
                'xlabel 与其它底部文本带重叠或间距不足（gap=%d px）', gap);
        end
    end
    bottom_margin = h - bands(index,2);
    if bottom_margin < 20
        error('battery:XLabelClipped', 'xlabel 距画布底部仅 %d px', bottom_margin);
    end
    band = struct('rows', bands(index,1:2), ...
        'width', bands(index,4)-bands(index,3)+1, ...
        'height', bands(index,2)-bands(index,1)+1, ...
        'ink', nnz(ink(bands(index,1):bands(index,2), ...
                       bands(index,3):bands(index,4))), ...
        'text_block_count', 1);
end

function blocks = split_column_blocks(cols, max_gap)
%SPLIT_COLUMN_BLOCKS 按列间隙拆文本块，字号内空隙保持为同一块。
    cols = cols(:).';
    starts = [true diff(cols) > max_gap];
    ends = [diff(cols) > max_gap true];
    blocks = [cols(starts); cols(ends)].';
end

function [left_title, right_title, rightmost_ink] = check_ytitle_ink(path, ax_pos, style)
%CHECK_YTITLE_INK 分别验证左/右轴标题的独立墨迹包围盒与画布安全边距。
    image = imread(path);
    if size(image, 3) == 1
        image = repmat(image, [1 1 3]);
    end
    gray = rgb2gray(image);
    ink = gray < 200;
    [h, w] = size(ink);
    left = round(ax_pos(1) * w);
    right = round((ax_pos(1) + ax_pos(3)) * w);
    left_roi = ink(:, 1:max(1, left-20));
    left_runs = merge_row_runs(split_runs(find(any(left_roi, 2))), 40);
    if isempty(left_runs)
        error('battery:MissingYTitle', '未检到左轴标题墨迹');
    end
    [~, left_index] = max(left_runs(:,2) - left_runs(:,1) + 1);
    left_rows = left_runs(left_index,1):left_runs(left_index,2);
    left_all_cols = find(any(left_roi(left_rows, :), 1));
    left_blocks = split_column_blocks(left_all_cols, 10);
    left_cols = left_blocks(1,1):left_blocks(1,2);
    left_rows = find(any(left_roi(:, left_cols), 2));
    left_title = [left_cols(1) left_rows(1) left_cols(end) left_rows(end)];
    left_width = left_title(3) - left_title(1) + 1;
    left_height = left_title(4) - left_title(2) + 1;
    if left_width < 40 || left_width > 140 || left_height < 900 || left_height > 1200 || ...
            left_title(1) < 15 || left_title(3) > left-120
        error('battery:BadYTitle', '左轴标题包围盒异常: [%d %d %d %d]', ...
            left_title(1), left_title(2), left_title(3), left_title(4));
    end
    if any(any(ink(:, 1:10)))
        error('battery:YTitleClipped', '左轴标题墨迹触及画布左边缘');
    end

    red = double(image(:,:,1));
    green = double(image(:,:,2));
    blue = double(image(:,:,3));
    ce_rgb = round(255 * hex_rgb(style.ce_color));
    color_distance = sum((double(image) - reshape(ce_rgb, 1, 1, 3)).^2, 3);
    blue_ink = (blue - red > 30) & (blue > 120) & ...
        (red < 220) & (color_distance < 140^2);
    right_roi = blue_ink(:, min(w, right+20):w);
    offset = min(w, right+20) - 1;
    right_runs = merge_row_runs(split_runs(find(any(right_roi, 2))), 40);
    if isempty(right_runs)
        error('battery:MissingYTitle', '未检到右轴标题墨迹');
    end
    [~, right_index] = max(right_runs(:,2) - right_runs(:,1) + 1);
    right_rows = right_runs(right_index,1):right_runs(right_index,2);
    right_all_cols = find(any(right_roi(right_rows, :), 1));
    right_blocks = split_column_blocks(right_all_cols, 10);
    right_cols = right_blocks(end,1):right_blocks(end,2);
    right_cols = right_cols + offset;
    right_rows = find(any(right_roi(:, right_cols-offset), 2));
    right_title = [right_cols(1) right_rows(1) right_cols(end) right_rows(end)];
    right_width = right_title(3) - right_title(1) + 1;
    right_height = right_title(4) - right_title(2) + 1;
    rightmost_ink = right_title(3);
    if right_width < 40 || right_width > 130 || right_height < 800 || right_height > 1150 || ...
            rightmost_ink > w-15
        error('battery:BadYTitle', '右轴标题包围盒异常: [%d %d %d %d]', ...
            right_title(1), right_title(2), right_title(3), right_title(4));
    end
    if any(any(blue_ink(:, w-9:w)))
        error('battery:YTitleClipped', '右轴标题墨迹触及画布右边缘');
    end
end

function merged = merge_row_runs(runs, max_gap)
%MERGE_ROW_RUNS 合并文字单词间的小空隙，保留刻度带之间的大间隔。
    merged = [];
    for k = 1:size(runs, 1)
        if isempty(merged) || runs(k,1) - merged(end,2) - 1 > max_gap
            merged(end+1,:) = runs(k,:); %#ok<AGROW>
        else
            merged(end,2) = runs(k,2);
        end
    end
end

function runs = split_runs(values)
%SPLIT_RUNS 把行号向量拆成连续区间 [start end]。
    values = values(:).';
    if isempty(values)
        runs = zeros(0,2);
        return;
    end
    starts = values([true diff(values) > 1]);
    ends = values([diff(values) > 1 true]);
    runs = [starts; ends].';
end

function pad_to_page(path, page_w, page_h, dpi)
%PAD_TO_PAGE exportgraphics 的页面像素取整可能差 1 px；补白边到固定画布。
    image = imread(path);
    if size(image, 3) == 1
        image = repmat(image, [1 1 3]);
    end
    target_w = round(page_w * dpi);
    target_h = round(page_h * dpi);
    if size(image,2) > target_w + 4 || size(image,1) > target_h + 4
        error('battery:BadCanvas', '导出内容超出固定页面过多: %dx%d > %dx%d', ...
            size(image,2), size(image,1), target_w, target_h);
    end
    if size(image,2) > target_w || size(image,1) > target_h
        x0 = floor((size(image,2) - target_w)/2) + 1;
        y0 = floor((size(image,1) - target_h)/2) + 1;
        image = image(y0:y0+target_h-1, x0:x0+target_w-1, :);
    end
    if size(image,2) ~= target_w || size(image,1) ~= target_h
        canvas = 255 * ones(target_h, target_w, 3, 'uint8');
        canvas(1:size(image,1), 1:size(image,2), :) = image;
        image = canvas;
    end
    if ~isequal(size(image), [target_h target_w 3])
        error('battery:BadCanvas', '画布归一化失败');
    end
    imwrite(image, path, 'tif', 'Resolution', dpi, 'WriteMode', 'overwrite');
end

function rgb = hex_rgb(hex)
    rgb = reshape(sscanf(hex, '%2x'), 1, 3) / 255;
end

function delete_temp(paths)
    for k = 1:numel(paths)
        if exist(paths{k}, 'file')
            delete(paths{k});
        end
    end
end

function close_if_handle(handle)
    if ishandle(handle)
        close(handle);
    end
end

function close_restore(fig, old_pwd)
    if ishandle(fig)
        close(fig);
    end
    cd(old_pwd);
end
