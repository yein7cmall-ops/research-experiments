`timescale 1ns/1ps
`default_nettype none
// Full digital pins at 50 MHz / 1 Mbps. Includes real top, adapter and both cores.
module serial_tb;
 reg clk=0,reset_n=0,rx=1;
 wire tx;
 twin_b dut(.clk(clk),.reset_n(reset_n),.uart_rx(rx),.uart_tx(tx));
 always #10 clk=!clk;
 reg [7:0] request[0:567],response[0:774];
 integer calls=0;
 always @(posedge clk)if(reset_n && dut.start)calls<=calls+1;
 function automatic [15:0] crc(input [15:0] previous,input [7:0] data);
  integer k;reg [15:0] v;
  begin v=previous;
   for(k=7;k>=0;k=k-1)v=(v<<1)^((v[15]^data[k])?16'h1021:16'h0000);
   crc=v;
  end
 endfunction
 task automatic send_req;
  integer i,k;
  begin
   for(i=0;i<568;i=i+1)begin
    rx=0;#1000;for(k=0;k<8;k=k+1)begin rx=request[i][k];#1000;end rx=1;#1000;
   end
  end
 endtask
 task automatic receive_reply;
  integer i,k;
  begin
   for(i=0;i<775;i=i+1)begin
    @(negedge tx);#500;if(tx!==0)$fatal(1,"bad start");
    for(k=0;k<8;k=k+1)begin #1000;response[i][k]=tx;end
    #1000;if(tx!==1)$fatal(1,"bad stop");
   end
  end
 endtask
 task automatic page(input [7:0] tag,input [7:0] op,input [31:0] data,input corrupt);
  integer i,prior;reg [15:0] v;reg [47:0] head;
  begin
   prior=calls;
   for(i=0;i<568;i=i+1)request[i]=0;
   request[0]="C";request[1]="X";request[2]="3";request[3]=tag;request[4]=8'h43;request[5]=op;
   for(i=0;i<4;i=i+1)request[6+i]=data[8*i+:8];
   v=16'hffff;for(i=0;i<566;i=i+1)v=crc(v,request[i]);
   request[566]=v[7:0]^corrupt;request[567]=v[15:8];
   if(corrupt)begin
    send_req();#20000;if(calls!=prior || tx!==1)$fatal(1,"bad CRC accepted");
   end else begin
    fork send_req();receive_reply();join
    if(response[0]!="C" || response[1]!="Y" || response[2]!="3" || response[3]!==tag || response[4]!==8'h43)$fatal(1,"bad echo");
    v=16'hffff;for(i=0;i<773;i=i+1)v=crc(v,response[i]);
    if((^v)===1'bx || {response[774],response[773]}!==v || calls-prior!=128)$fatal(1,"corrupt response");
    for(i=0;i<6;i=i+1)head[8*i+:8]=response[5+i];
    if(head[47:24]!=={16'h5243,op} || head[2])$fatal(1,"bad application frame");
    if(op==8'hc1 && (!head[4] || !head[1] || !head[5]))$fatal(1,"expected first action 1 and feedback wait");
    if(op!=8'hc1 && (!head[0] || head[1]))$fatal(1,"not ready");
    $display("verified digital UART page %h header %h",tag,head);#12000;
   end
  end
 endtask
 initial begin
  #200;reset_n=1;#40000;
  page(0,8'hc1,0,1);
  page(1,8'hc0,0,0);
  page(2,8'hc1,{7'd0,1'b0,5'd24,1'b0,16'h3333,2'd1},0);
  page(3,8'hc2,32'hf0,0);
  if(dut.core.agent.bg.observations!==2 || dut.core.agent.bg.live!==2)$fatal(1,"unexpected growth");
  $display("PASS: digital UART reset, action, delayed feedback, 3 x 128 words, CRC rejection");$finish;
 end
 initial begin #55000000;$fatal(1,"serial timeout");end
endmodule
`default_nettype wire
